#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Plan A: 30GB + Gmail Add On -> 30GB + AI Ultra -> AI Ultra.

Chỉ tạo tham số thanh toán Billing 9.1.0 và mở hộp thoại thanh toán Play, không tự động bấm mua.
"""

import argparse
import json
import sys
import threading
import time
from pathlib import Path

STAGE_INITIAL = "initial"
STAGE_ADD_ULTRA = "add-ultra"
STAGE_STRIP_BASE = "strip-base"
STAGE_AUTO = "auto"
STAGE_INSPECT = "inspect"

BASE_SKU = "g1.30gb"
GMAIL_SKU = "g1.workspace_addon"
ULTRA_SKU = "g1.ai.pro"
WITHOUT_PRORATION = 3
DEFAULT_STATE_PATH = "multiline-ultra-report/plan-a-state.json"
DEFAULT_BILLING_MODULE = "/data/local/tmp/module_910.apk"
DEFAULT_BILLING_MODULE_SOURCE = str(
    Path(__file__).resolve().parent / "modules" / "module_910.apk"
)


class OfferSelectionError(ValueError):
    """Không có Offer nào đáp ứng điều kiện của giai đoạn hiện tại."""


class StateError(RuntimeError):
    """Trạng thái đơn hàng hoặc luồng thiết bị không đủ điều kiện để chạy tiếp."""


class UserAborted(RuntimeError):
    """Người dùng chưa xác nhận kết quả ở hộp thoại thanh toán."""


def _micros(value):
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def select_regular_offer(offers, product_id):
    """Chọn Offer trả phí hàng tháng thông thường (1 giai đoạn)."""
    for row in offers:
        if row.get("product") != product_id or not row.get("token"):
            continue
        phases = row.get("phases")
        if not isinstance(phases, list) or len(phases) != 1:
            continue
        recurring = phases[0]
        if recurring.get("period") == "P1M" and (_micros(recurring.get("micros")) or 0) > 0:
            return row
    raise OfferSelectionError("%s không có Offer P1M trả phí thông thường 1 giai đoạn" % product_id)


class StateStore:
    """Lưu purchaseToken mới nhất và Offer token của từng gói phục vụ đổi gói liên tiếp."""

    VERSION = 1

    def __init__(self, path):
        self.path = Path(path)

    @staticmethod
    def empty():
        return {
            "version": StateStore.VERSION,
            "latest_token": "",
            "products": [],
            "offer_tokens": {},
            "last_stage": "",
            "history": [],
        }

    def load(self):
        if not self.path.exists():
            return self.empty()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise StateError("Không thể đọc trạng thái đơn hàng: %s" % exc) from exc
        valid = (
            isinstance(data, dict)
            and data.get("version") == self.VERSION
            and isinstance(data.get("latest_token"), str)
            and isinstance(data.get("products"), list)
            and isinstance(data.get("offer_tokens"), dict)
            and isinstance(data.get("last_stage"), str)
            and isinstance(data.get("history"), list)
        )
        if not valid:
            raise StateError("Định dạng trạng thái đơn hàng không hợp lệ; vui lòng sao lưu file trạng thái rồi chạy lại từ initial")
        return data

    def save(self, state):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.path)

    def record(self, purchase, offer_tokens, stage):
        token = purchase.get("purchaseToken") if purchase else ""
        if not token:
            raise StateError("Thiếu purchaseToken mới nhất, dừng các bước tiếp theo")
        state = self.load()
        state["latest_token"] = token
        state["products"] = list(purchase.get("products") or [])
        merged = dict(state.get("offer_tokens") or {})
        merged.update({key: value for key, value in offer_tokens.items() if value})
        state["offer_tokens"] = merged
        state["last_stage"] = stage
        state["history"].append({
            "stage": stage,
            "purchaseToken": token,
            "products": state["products"],
            "purchaseTime": purchase.get("purchaseTime", 0),
        })
        state["history"] = state["history"][-20:]
        self.save(state)
        return state


def build_launch_message(stage, offers, state):
    """Tạo thông điệp Frida launch cho các giai đoạn cố định của Plan A."""
    saved_tokens = state.get("offer_tokens") or {}
    old_token = "" if stage == STAGE_INITIAL else state.get("latest_token") or ""
    if stage != STAGE_INITIAL and not old_token:
        raise StateError("Không có purchaseToken của giai đoạn trước; vui lòng hoàn thành giai đoạn trước đó")

    if stage == STAGE_INITIAL:
        items = [
            {"product": BASE_SKU, "offerToken": select_regular_offer(offers, BASE_SKU)["token"], "keep": False},
            {"product": GMAIL_SKU, "offerToken": select_regular_offer(offers, GMAIL_SKU)["token"], "keep": False},
        ]
    elif stage == STAGE_ADD_ULTRA:
        base_token = saved_tokens.get(BASE_SKU)
        if not base_token:
            raise StateError("Thiếu Offer token gốc của 30GB; vui lòng chạy lại từ initial")
        items = [
            {"product": BASE_SKU, "offerToken": base_token, "keep": True},
            {
                "product": ULTRA_SKU,
                "offerToken": select_regular_offer(offers, ULTRA_SKU)["token"],
                "keep": False,
                "replaceFrom": GMAIL_SKU,
                "replacementMode": WITHOUT_PRORATION,
            },
        ]
    elif stage == STAGE_STRIP_BASE:
        ultra_token = saved_tokens.get(ULTRA_SKU)
        if not ultra_token:
            raise StateError("Thiếu Offer token gốc của Ultra; vui lòng chạy lại từ add-ultra")
        items = [{"product": ULTRA_SKU, "offerToken": ultra_token, "keep": False}]
    else:
        raise ValueError("Giai đoạn đặt hàng không được hỗ trợ: %s" % stage)

    message = {
        "action": "launch",
        "stage": stage,
        "oldToken": old_token,
        "items": items,
        "expectedProducts": [row["product"] for row in items],
    }
    if stage == STAGE_STRIP_BASE:
        message["replacementMode"] = WITHOUT_PRORATION
    return message


FRIDA_JS = r'''// Plan A: Thay thế cấp Item trên Billing 9.1.0, không tự động xác nhận mua.
var dexLoader = null, ctxRef = null, clientRef = null;
var pdMap = {}, replacementParamsClass = null, billingReady = false, pending = [];
var KEEP_EXISTING = 6;
function L(value) { Java.classFactory.loader = value; }
function S(value) { send(value); }

function getActivity() {
  L(null);
  try {
    var AT = Java.use("android.app.ActivityThread");
    var Activity = Java.use("android.app.Activity");
    var activities = AT.currentActivityThread().mActivities.value;
    var iterator = activities.values().iterator();
    while (iterator.hasNext()) {
      var record = iterator.next();
      var field = record.getClass().getDeclaredField("activity");
      field.setAccessible(true);
      var activity = Java.cast(field.get(record), Activity);
      if (!activity.isFinishing() && !activity.isDestroyed()) return activity;
    }
  } catch (e) { S({ev: "error", where: "getActivity", message: String(e)}); }
  return null;
}

function queryProducts(products) {
  L(dexLoader);
  var Product = Java.use("com.android.billingclient.api.QueryProductDetailsParams$Product");
  var Params = Java.use("com.android.billingclient.api.QueryProductDetailsParams");
  var Listener = Java.use("com.android.billingclient.api.ProductDetailsResponseListener");
  var callback = Java.registerClass({
    name: "pa.Q" + Date.now(), implements: [Listener], methods: {
      onProductDetailsResponse: function(result, detailsOrResult, maybeList) {
        try {
          L(dexLoader);
          var list = maybeList || (detailsOrResult && detailsOrResult.getProductDetailsList
            ? detailsOrResult.getProductDetailsList() : detailsOrResult);
          var code = result.getResponseCode();
          if (code !== 0) {
            S({ev: "error", where: "queryProducts", code: code,
               message: String(result.getDebugMessage() || "")});
            return;
          }
          var PD = Java.use("com.android.billingclient.api.ProductDetails");
          var Offer = Java.use("com.android.billingclient.api.ProductDetails$SubscriptionOfferDetails");
          var Phase = Java.use("com.android.billingclient.api.ProductDetails$PricingPhase");
          var rows = [];
          pdMap = {};
          for (var i = 0; list && i < list.size(); i++) {
            var pd = Java.cast(list.get(i), PD);
            var productId = String(pd.getProductId());
            pdMap[productId] = pd;
            var offers = pd.getSubscriptionOfferDetails();
            if (!offers) continue;
            for (var j = 0; j < offers.size(); j++) {
              var offer = Java.cast(offers.get(j), Offer);
              var phaseList = offer.getPricingPhases().getPricingPhaseList();
              var phases = [];
              for (var k = 0; k < phaseList.size(); k++) {
                var phase = Java.cast(phaseList.get(k), Phase);
                phases.push({
                  micros: String(phase.getPriceAmountMicros()),
                  period: String(phase.getBillingPeriod()),
                  cycles: phase.getBillingCycleCount(),
                  formatted: String(phase.getFormattedPrice())
                });
              }
              rows.push({
                product: productId,
                id: String(offer.getOfferId()),
                token: String(offer.getOfferToken()),
                title: String(pd.getTitle()),
                phases: phases
              });
            }
          }
          S({ev: "offers", rows: rows});
        } catch (e) { S({ev: "error", where: "onProductDetails", message: String(e)}); }
      }
    }
  });
  var requested = Java.use("java.util.ArrayList").$new();
  for (var i = 0; i < products.length; i++) {
    requested.add(Product.newBuilder().setProductId(products[i]).setProductType("subs").build());
  }
  clientRef.queryProductDetailsAsync(Params.newBuilder().setProductList(requested).build(), callback.$new());
}

function launch(message) {
  S({ev: "launch_stage", detail: "begin"});
  L(dexLoader);
  if (!replacementParamsClass) throw new Error("Plan A yêu cầu API thay thế cấp Item của Billing 9.1.0");
  var PDP = Java.use("com.android.billingclient.api.BillingFlowParams$ProductDetailsParams");
  var BFP = Java.use("com.android.billingclient.api.BillingFlowParams");
  var list = Java.use("java.util.ArrayList").$new();
  for (var i = 0; i < message.items.length; i++) {
    var item = message.items[i];
    var pd = pdMap[item.product];
    if (!pd) throw new Error("Chưa tải được ProductDetails: " + item.product);
    var builder = PDP.newBuilder().setProductDetails(pd);
    if (item.keep) {
      var kept = replacementParamsClass.newBuilder()
        .setOldProductId(item.product).setReplacementMode(KEEP_EXISTING).build();
      builder = builder.setSubscriptionProductReplacementParams(kept);
    } else {
      if (!item.offerToken) throw new Error("Thiếu offerToken: " + item.product);
      builder = builder.setOfferToken(item.offerToken);
      if (item.replaceFrom) {
        var replacement = replacementParamsClass.newBuilder()
          .setOldProductId(item.replaceFrom).setReplacementMode(item.replacementMode).build();
        builder = builder.setSubscriptionProductReplacementParams(replacement);
      }
    }
    list.add(builder.build());
  }
  var flow = BFP.newBuilder().setProductDetailsParamsList(list);
  if (message.oldToken) {
    var SUP = Java.use("com.android.billingclient.api.BillingFlowParams$SubscriptionUpdateParams");
    var update = SUP.newBuilder().setOldPurchaseToken(message.oldToken);
    if (message.replacementMode) update = update.setSubscriptionReplacementMode(message.replacementMode);
    flow = flow.setSubscriptionUpdateParams(update.build());
  }
  S({ev: "launch_stage", detail: "params_built", items: message.items.length});
  var params = flow.build();
  var activity = getActivity();
  if (!activity) { S({ev: "error", where: "launch", message: "Không có Activity khả dụng"}); return; }
  L(null);
  var Handler = Java.use("android.os.Handler"), Looper = Java.use("android.os.Looper");
  var Runnable = Java.use("java.lang.Runnable");
  var runner = Java.registerClass({
    name: "pa.R" + Date.now(), implements: [Runnable], methods: {
      run: function() {
        try {
          L(dexLoader);
          var Activity = Java.use("android.app.Activity");
          var result = clientRef.launchBillingFlow(Java.cast(activity, Activity), params);
          S({ev: "launched", stage: message.stage, code: result.getResponseCode(),
             message: String(result.getDebugMessage() || "")});
        } catch (e) { S({ev: "error", where: "launchBillingFlow", message: String(e)}); }
      }
    }
  });
  Handler.$new(Looper.getMainLooper()).post(runner.$new());
}

function queryPurchases() {
  L(dexLoader);
  var Params = Java.use("com.android.billingclient.api.QueryPurchasesParams");
  var Listener = Java.use("com.android.billingclient.api.PurchasesResponseListener");
  var callback = Java.registerClass({
    name: "pa.P" + Date.now(), implements: [Listener], methods: {
      onQueryPurchasesResponse: function(result, list) {
        try {
          var rows = [];
          var Purchase = Java.use("com.android.billingclient.api.Purchase");
          for (var i = 0; list && i < list.size(); i++) {
            var purchase = Java.cast(list.get(i), Purchase);
            var source = purchase.getProducts(), products = [];
            for (var j = 0; j < source.size(); j++) products.push(String(source.get(j)));
            var orderId = "";
            try { orderId = String(purchase.getOrderId() || ""); } catch (_) {}
            rows.push({
              products: products,
              purchaseToken: String(purchase.getPurchaseToken()),
              purchaseTime: Number(String(purchase.getPurchaseTime())),
              purchaseState: purchase.getPurchaseState(),
              acknowledged: purchase.isAcknowledged(),
              orderId: orderId
            });
          }
          S({ev: "purchases", code: result.getResponseCode(), rows: rows});
        } catch (e) { S({ev: "error", where: "queryPurchases", message: String(e)}); }
      }
    }
  });
  clientRef.queryPurchasesAsync(Params.newBuilder().setProductType("subs").build(), callback.$new());
}

function handle(message) {
  try {
    if (message.action === "query") queryProducts(message.products || []);
    else if (message.action === "launch") launch(message);
    else if (message.action === "verify") queryPurchases();
  } catch (e) { S({ev: "error", where: String(message.action || "command"), message: String(e)}); }
}

function commandHandler(message) {
  if (!billingReady) pending.push(message);
  else handle(message);
  recv("command", commandHandler);
}
recv("command", commandHandler);

function boot() {
  Java.perform(function() {
    try {
      L(null);
      ctxRef = Java.use("android.app.ActivityThread").currentApplication().getApplicationContext();
      var Dex = Java.use("dalvik.system.DexClassLoader");
      dexLoader = Dex.$new("/data/local/tmp/module_910.apk",
        ctxRef.getCodeCacheDir().getAbsolutePath(), null, ctxRef.getClassLoader());
      L(dexLoader);
      var BillingClient = Java.use("com.android.billingclient.api.BillingClient");
      var PurchaseListener = Java.use("com.android.billingclient.api.PurchasesUpdatedListener");
      var listener = Java.registerClass({
        name: "pa.L" + Date.now(), implements: [PurchaseListener], methods: {
          onPurchasesUpdated: function(result, purchases) {
            S({ev: "purchase_cb", code: result.getResponseCode(),
               message: String(result.getDebugMessage() || "")});
          }
        }
      });
      var builder = BillingClient.newBuilder(ctxRef).setListener(listener.$new());
      try {
        var Pending = Java.use("com.android.billingclient.api.PendingPurchasesParams");
        builder.enablePendingPurchases(Pending.newBuilder().enableOneTimeProducts().build());
      } catch (_) {
        try { builder.enablePendingPurchases(); } catch (_) {}
      }
      clientRef = builder.build();
      try {
        replacementParamsClass = Java.use("com.android.billingclient.api.BillingFlowParams$ProductDetailsParams$SubscriptionProductReplacementParams");
      } catch (_) { replacementParamsClass = null; }
      var StateListener = Java.use("com.android.billingclient.api.BillingClientStateListener");
      var stateListener = Java.registerClass({
        name: "pa.S" + Date.now(), implements: [StateListener], methods: {
          onBillingSetupFinished: function(result) {
            var code = result.getResponseCode();
            if (code !== 0) {
              S({ev: "error", where: "billingSetup", code: code,
                 message: String(result.getDebugMessage() || "")});
              return;
            }
            if (!replacementParamsClass) {
              S({ev: "error", where: "billingSetup", message: "Không tìm thấy API thay thế cấp Item của Billing 9.1.0"});
              return;
            }
            billingReady = true;
            S({ev: "ready"});
            for (var i = 0; i < pending.length; i++) handle(pending[i]);
            pending = [];
          },
          onBillingServiceDisconnected: function() { billingReady = false; S({ev: "disconnected"}); }
        }
      });
      clientRef.startConnection(stateListener.$new());
    } catch (e) { S({ev: "error", where: "boot", message: String(e)}); }
  });
}

var tries = 0;
var timer = setInterval(function() {
  try {
    L(null);
    var app = Java.use("android.app.ActivityThread").currentApplication();
    tries++;
    if (app || tries > 10) { clearInterval(timer); boot(); }
  } catch (_) {
    tries++;
    if (tries > 10) { clearInterval(timer); boot(); }
  }
}, 400);
setInterval(function() {}, 1000);
'''


def auto_stages():
    return [STAGE_INITIAL, STAGE_ADD_ULTRA, STAGE_STRIP_BASE]


def can_advance(launched, purchase):
    return bool(
        launched and launched.get("code") == 0 and purchase and purchase.get("purchaseToken")
    )


def select_stage_purchase(purchases, expected_products, previous_tokens=()):
    expected = set(expected_products)
    if isinstance(previous_tokens, str):
        previous_tokens = {previous_tokens}
    else:
        previous_tokens = set(previous_tokens)
    candidates = []
    for row in purchases:
        if row.get("purchaseState", 1) != 1:
            continue
        token = row.get("purchaseToken") or ""
        if not token or token in previous_tokens:
            continue
        if expected == set(row.get("products") or []):
            candidates.append(row)
    if not candidates:
        return None
    return max(candidates, key=lambda row: int(row.get("purchaseTime") or 0))


def select_deferred_strip_purchase(purchases, previous_token):
    """Chấp nhận đơn mới chỉ có Ultra, hoặc gói chuyển đổi bỏ 30GB khi hết hạn đã xác nhận thủ công."""
    immediate = select_stage_purchase(purchases, {ULTRA_SKU}, previous_token)
    if immediate:
        return immediate
    for row in purchases:
        if (
            row.get("purchaseState", 1) == 1
            and row.get("purchaseToken") == previous_token
            and set(row.get("products") or []) == {BASE_SKU, ULTRA_SKU}
        ):
            return row
    return None


def library_row_to_purchase(raw):
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    token = data.get("purchaseToken") or ""
    products = data.get("productIds") or []
    if not token or not products:
        return None
    return {
        "products": products,
        "purchaseToken": token,
        "purchaseTime": data.get("purchaseTime", 0),
        "purchaseState": 1 if data.get("purchaseState") == 0 else 0,
        "orderId": data.get("orderId", ""),
    }


def query_library_purchases(device):
    """Đọc trực tiếp Play library.db để tránh lỗi nạp lớp hoặc timeout của callback Frida Purchase."""
    remote = "/data/local/tmp/plan_a_library_live.db"
    local = Path("multiline-ultra-report/library-live.db")
    local.parent.mkdir(parents=True, exist_ok=True)
    device.sh(
        "shell",
        "cp /data/data/com.android.vending/databases/library.db %s 2>/dev/null; chmod 666 %s" % (
            remote, remote,
        ),
    )
    device.sh("pull", remote, str(local), check=True)
    import sqlite3
    con = sqlite3.connect(str(local))
    try:
        raw_rows = con.execute(
            "select inapp_purchase_data from ownership where doc_id like '%g1.%'"
        ).fetchall()
    finally:
        con.close()
    rows = [library_row_to_purchase(raw) for (raw,) in raw_rows]
    return [row for row in rows if row]


def products_for_query(stage):
    if stage == STAGE_INITIAL:
        return [BASE_SKU, GMAIL_SKU]
    if stage == STAGE_ADD_ULTRA:
        return [BASE_SKU, ULTRA_SKU]
    if stage == STAGE_STRIP_BASE:
        return [ULTRA_SKU]
    return [BASE_SKU, GMAIL_SKU, ULTRA_SKU]


def validate_stage_state(stage, state):
    prerequisites = {
        STAGE_ADD_ULTRA: (STAGE_INITIAL, {BASE_SKU, GMAIL_SKU}),
        STAGE_STRIP_BASE: (STAGE_ADD_ULTRA, {BASE_SKU, ULTRA_SKU}),
    }
    if stage not in prerequisites:
        return
    previous_stage, expected_products = prerequisites[stage]
    if state.get("last_stage") != previous_stage or set(state.get("products") or []) != expected_products:
        raise StateError(
            "Trạng thái không khớp với %s; vui lòng hoàn thành %s và kiểm tra lại gói %s trước" % (
                stage, previous_stage, sorted(expected_products),
            )
        )


class StageController:
    def __init__(self, bridge, store, confirm, verify_retries=1, retry_delay=0):
        self.bridge = bridge
        self.store = store
        self.confirm = confirm
        self.verify_retries = max(1, verify_retries)
        self.retry_delay = max(0, retry_delay)

    def run(self, stage):
        state = self.store.load()
        validate_stage_state(stage, state)
        offers = self.bridge.query(products_for_query(stage))
        message = build_launch_message(stage, offers, state)
        previous_tokens = {
            row.get("purchaseToken") for row in self.bridge.verify() if row.get("purchaseToken")
        }
        previous_tokens.add(message["oldToken"])
        launched = self.bridge.launch(message)
        if launched.get("code") != 0:
            raise StateError("Mở hộp thoại thanh toán thất bại: %s" % launched.get("message", launched))
        if not self.confirm(message):
            raise UserAborted("Chưa xác nhận mua hàng, quy trình đã dừng")

        purchase = None
        for attempt in range(self.verify_retries):
            if stage == STAGE_STRIP_BASE:
                purchase = select_deferred_strip_purchase(
                    self.bridge.verify(), message["oldToken"],
                )
            else:
                purchase = select_stage_purchase(
                    self.bridge.verify(), message["expectedProducts"], previous_tokens,
                )
            if purchase or attempt + 1 >= self.verify_retries:
                break
            time.sleep(self.retry_delay)
        if not can_advance(launched, purchase):
            raise StateError("Không tra cứu thấy đơn hàng mới khớp hoàn toàn với gói ở giai đoạn này; không chuyển sang bước tiếp theo")

        offer_tokens = {row["product"]: row["offerToken"] for row in message["items"]}
        self.store.record(purchase, offer_tokens, stage)
        return purchase

    def run_auto(self):
        return [self.run(stage) for stage in auto_stages()]


def ensure_billing_module(device_module, remote_path, local_source):
    """Billing 9.1.0 bắt buộc đẩy từ file APK cục bộ chỉ định, không lùi về bản cũ."""
    if not local_source:
        raise StateError("Bắt buộc phải cung cấp file APK Billing 9.1.0 cục bộ")
    source = Path(local_source)
    if not source.is_file():
        raise StateError("Không tìm thấy file module Billing cục bộ: %s" % source)
    device_module.sh("push", str(source), remote_path, timeout=120, check=True)


class FridaBridge:
    def __init__(self, timeout=90, frida_port=27042, billing_module=DEFAULT_BILLING_MODULE,
                 billing_module_source=DEFAULT_BILLING_MODULE_SOURCE):
        self.timeout = timeout
        self.frida_port = frida_port
        self.billing_module = billing_module
        self.billing_module_source = billing_module_source
        self.events = {}
        self.payloads = {}
        self.session = None
        self.script = None
        self.device = None

    def __enter__(self):
        import frida
        import plan_a_device as device

        self.device = device
        device.ADB = device.find_adb()
        device.pick_device()
        device.ensure_root()
        device.ensure_network()
        device.stop_frida_server()
        device.ensure_vending()
        pid = device.launch_app()
        if not pid:
            raise StateError("Khởi chạy tiến trình Google One thất bại")
        try:
            device.ensure_frida_server(self.frida_port)
            ensure_billing_module(device, self.billing_module, self.billing_module_source)
            device.sh("forward", "tcp:%d" % self.frida_port, "tcp:%d" % self.frida_port)
            remote = frida.get_device_manager().add_remote_device("127.0.0.1:%d" % self.frida_port)
            self.session = remote.attach(pid)
            source = FRIDA_JS.replace(DEFAULT_BILLING_MODULE, self.billing_module)
            self.script = self.session.create_script(source)
            self.script.on("message", self._on_message)
            self.script.load()
            self._wait("ready")
            return self
        except Exception:
            device.stop_frida_server()
            raise

    def __exit__(self, exc_type, exc_value, traceback):
        if self.script:
            try:
                self.script.unload()
            except Exception:
                pass
        if self.session:
            try:
                self.session.detach()
            except Exception:
                pass
        if self.device:
            try:
                self.device.stop_frida_server()
            except Exception:
                pass

    def _on_message(self, message, _data):
        if message.get("type") != "send":
            payload = {"ev": "error", "where": "frida", "message": str(message)}
        else:
            payload = message.get("payload") or {}
        event = payload.get("ev", "")
        if not event:
            return
        if event == "launch_stage":
            print("   [launch] %s" % payload, flush=True)
        self.payloads[event] = payload
        if event in self.events:
            self.events[event].set()
        if event == "error":
            for waiter in self.events.values():
                waiter.set()

    def _wait(self, event):
        if event not in self.payloads and "error" not in self.payloads:
            waiter = self.events.setdefault(event, threading.Event())
            if not waiter.wait(self.timeout):
                raise StateError("Hết thời gian chờ sự kiện Frida: %s" % event)
        if "error" in self.payloads:
            error = self.payloads.pop("error")
            raise StateError("%s: %s" % (error.get("where", "Frida"), error.get("message", error)))
        return self.payloads.get(event) or {}

    def query(self, products):
        print("   [host] query %s" % products, flush=True)
        self.events.setdefault("offers", threading.Event()).clear()
        self.payloads.pop("offers", None)
        self.payloads.pop("error", None)
        self.script.post({"type": "command", "action": "query", "products": products})
        rows = list(self._wait("offers").get("rows") or [])
        print("   [host] offers=%d" % len(rows), flush=True)
        return rows

    def launch(self, message):
        print("   [host] launch %s" % message.get("stage"), flush=True)
        self.events.setdefault("launched", threading.Event()).clear()
        self.payloads.pop("launched", None)
        self.payloads.pop("error", None)
        self.script.post({"type": "command", **message})
        return self._wait("launched")

    def verify(self):
        if not self.device:
            raise StateError("Chưa thiết lập kết nối thiết bị")
        return query_library_purchases(self.device)


def print_offers(rows):
    for row in rows:
        phases = " → ".join(
            "%s/%s" % (phase.get("formatted"), phase.get("period"))
            for phase in row.get("phases", [])
        )
        print("%s | %s | %s" % (row.get("product"), row.get("id"), phases))


def print_purchases(rows):
    if not rows:
        print("Không tìm thấy gói đăng ký đang hoạt động.")
    for row in sorted(rows, key=lambda item: int(item.get("purchaseTime") or 0), reverse=True):
        token = row.get("purchaseToken") or ""
        print("products=%s | token=%s… | time=%s | state=%s" % (
            ",".join(row.get("products") or []), token[:12], row.get("purchaseTime"), row.get("purchaseState"),
        ))


def manual_confirm(message):
    print("\nGiai đoạn: %s" % message["stage"])
    for row in message["items"]:
        print("  %s %s" % ("[Giữ lại]" if row["keep"] else "[Thêm mới/Thay thế]", row["product"]))
    if message["stage"] == STAGE_INITIAL:
        print("Bước 1: Vui lòng đối chiếu số tiền trả hôm nay của 30GB và Gmail Add On, từng ưu đãi và tổng giá kỳ sau.")
    elif message["stage"] == STAGE_ADD_ULTRA:
        print("Bước 2: Vui lòng đối chiếu giữ 30GB, thay Gmail Add On bằng Ultra, cùng việc Ultra có hiệu lực ngay, tổng hôm nay, ngày trừ tiền gộp đơn đầu tiên và tổng giá kỳ sau.")
    elif message["stage"] == STAGE_STRIP_BASE:
        print("Bước 3: Vui lòng đối chiếu sau khi bỏ 30GB chỉ giữ lại Ultra, cùng tổng hôm nay, giá kỳ sau và ngày hiệu lực. Sau khi hoàn tất, vào trang Đăng ký trên Play kiểm tra lần thanh toán tới chỉ gồm Ultra; chu kỳ hiện tại có thể vẫn hiển thị gói kết hợp.")
    else:
        raise StateError("Giai đoạn xác nhận không xác định: %s" % message["stage"])
    print("Script sẽ không bấm đăng ký. Sau khi mua xong và kết quả đúng, nhập y để tra cứu lại; nhập khác sẽ dừng.")
    try:
        return input("Xác nhận tra cứu lại? [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Plan A: 30GB+Gmail -> 30GB+AI Ultra -> AI Ultra (xác nhận thủ công)"
    )
    parser.add_argument("--stage", default=STAGE_INSPECT,
                        choices=[STAGE_INSPECT, STAGE_INITIAL, STAGE_ADD_ULTRA, STAGE_STRIP_BASE, STAGE_AUTO])
    parser.add_argument("--state", default=DEFAULT_STATE_PATH, help="File JSON lưu trạng thái đơn hàng cục bộ")
    parser.add_argument("--timeout", type=int, default=90, help="Số giây chờ cho mỗi sự kiện Frida")
    parser.add_argument("--frida-port", type=int, default=27042, help="Cổng Frida sau khi forward về máy tính")
    parser.add_argument("--billing-module", default=DEFAULT_BILLING_MODULE,
                        help="Đường dẫn module Billing 9.1.0 trên thiết bị")
    parser.add_argument("--billing-module-source", default=DEFAULT_BILLING_MODULE_SOURCE,
                        help="File APK Billing 9.1.0 cục bộ")
    return parser.parse_args(argv)


def configure_console():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv=None):
    configure_console()
    args = parse_args(argv)
    store = StateStore(args.state)
    try:
        with FridaBridge(timeout=args.timeout, frida_port=args.frida_port,
                         billing_module=args.billing_module,
                         billing_module_source=args.billing_module_source) as bridge:
            if args.stage == STAGE_INSPECT:
                print("=== ProductDetails / Offers ===")
                print_offers(bridge.query(products_for_query(STAGE_INSPECT)))
                print("\n=== Purchases ===")
                print_purchases(bridge.verify())
                return 0
            controller = StageController(
                bridge, store, manual_confirm, verify_retries=6, retry_delay=5,
            )
            if args.stage == STAGE_AUTO:
                controller.run_auto()
            else:
                controller.run(args.stage)
            print("Giai đoạn này đã được tra cứu và lưu lại. File trạng thái: %s" % store.path.resolve())
            return 0
    except UserAborted as exc:
        print("Đã dừng: %s" % exc)
        return 2
    except (OfferSelectionError, StateError, RuntimeError) as exc:
        print("Lỗi: %s" % exc)
        return 1
    except KeyboardInterrupt:
        print("Người dùng đã ngắt tiến trình.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
