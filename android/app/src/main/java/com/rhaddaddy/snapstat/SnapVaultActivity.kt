package com.rhaddaddy.snapstat

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.Message
import android.view.Gravity
import android.view.ViewGroup
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.URLUtil
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import org.json.JSONObject

/**
 * SnapVault opened inside SNAP Stat, so the files you export there come straight in, with no file picker.
 *
 * You sign in to SnapVault yourself, once (the window keeps you signed in). SNAP Stat presses nothing and reads nothing
 * from SnapVault's pages: it only takes the files SnapVault hands over when YOU tap one of its export buttons (the
 * decks & collections .json and the match history .csv). Each one goes into SNAP Stat's waiting list, and the app
 * imports them together when you tap Done. Nothing is taken on any site but snapvault.app.
 *
 * Sign-in pop-ups (Google and the like) open as a second window over the page, the same way the web shop's do.
 */
class SnapVaultActivity : Activity() {
    companion object {
        const val HOME = "https://www.snapvault.app/"
        private const val MAX_CHARS = 8_000_000
        // Runs inside SnapVault's page. A website usually builds an export file in the page and "downloads" it; this keeps
        // hold of that file so it can be handed to SNAP Stat instead of the phone's Downloads folder.
        private const val HOOK = """(function(){
  if (window.__ssv || !window.SnapStatVault || !/(^|\.)snapvault\.app$/.test(location.hostname)) return;
  window.__ssv = 1;
  var blobs = {}, order = [], names = {};
  var mk = URL.createObjectURL;
  URL.createObjectURL = function(b){
    var u = mk.apply(URL, arguments);
    try {
      if (b instanceof Blob && b.size < 8000000 && !/^(image|video|audio|font)\//.test(b.type || '')) {
        blobs[u] = b; order.push(u);
        if (order.length > 12) delete blobs[order.shift()];
      }
    } catch (e) {}
    return u;
  };
  function send(name, blob){
    var r = new FileReader();
    r.onload = function(){ try { SnapStatVault.file(String(name || ''), String(r.result || '')); } catch (e) {} };
    r.onerror = function(){ try { SnapStatVault.failed(String(name || '')); } catch (e) {} };
    r.readAsText(blob);
  }
  function take(a){
    try {
      if (!a || !a.hasAttribute || !a.hasAttribute('download')) return false;
      var h = String(a.href || ''), n = a.getAttribute('download') || '';
      if (h.indexOf('blob:') === 0 && blobs[h]) { send(n, blobs[h]); return true; }
      if (h.indexOf('data:') === 0 && h.length < 11000000) { fetch(h).then(function(r){ return r.blob(); }).then(function(b){ send(n, b); }).catch(function(){ SnapStatVault.failed(n); }); return true; }
      if (n) names[h] = n;
    } catch (e) {}
    return false;
  }
  document.addEventListener('click', function(e){
    var a = e.target && e.target.closest ? e.target.closest('a[download]') : null;
    if (a && take(a)) e.preventDefault();
  }, true);
  var ck = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function(){ if (take(this)) return; return ck.apply(this, arguments); };
  window.__ssvGet = function(url, name){
    var nm = names[url] || name || '';
    if (blobs[url]) { send(nm, blobs[url]); return; }
    fetch(url, { credentials: 'include' }).then(function(r){ if (!r.ok) throw 0; return r.blob(); })
      .then(function(b){ if (b.size > 8000000) throw 0; send(nm, b); })
      .catch(function(){ try { SnapStatVault.failed(String(nm)); } catch (e) {} });
  };
})();"""
    }

    private lateinit var web: WebView
    private lateinit var frame: FrameLayout
    private lateinit var title: TextView
    private lateinit var hint: TextView
    private var popup: WebView? = null
    private var popupLeft = false
    private val main = Handler(Looper.getMainLooper())
    private val seen = HashSet<Int>()
    private var caught = 0

    private fun isVault(url: String?): Boolean = try {
        val h = Uri.parse(url ?: "").host ?: ""
        h == "snapvault.app" || h.endsWith(".snapvault.app")
    } catch (e: Exception) { false }

    /** Links to other apps (mail, a sign-in app) open outside; web pages stay in the window. */
    private fun openOutside(u: Uri?): Boolean {
        if (u == null || u.scheme == "https" || u.scheme == "http" || u.scheme == "blob" || u.scheme == "data" || u.scheme == "about") return false
        try { startActivity(Intent(Intent.ACTION_VIEW, u)) } catch (_: Exception) {}
        return true
    }

    private fun hook() { if (::web.isInitialized && isVault(web.url)) web.evaluateJavascript(HOOK, null) }

    @SuppressLint("SetJavaScriptEnabled", "JavascriptInterface")
    override fun onCreate(saved: Bundle?) {
        super.onCreate(saved)
        TrackerLog.attach(applicationContext)
        val dp = resources.displayMetrics.density
        val bar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
            setBackgroundColor(Color.parseColor("#14112B")); setPadding((12 * dp).toInt(), (8 * dp).toInt(), (8 * dp).toInt(), (8 * dp).toInt())
        }
        title = TextView(this).apply { text = "SnapVault"; setTextColor(Color.WHITE); textSize = 17f }
        bar.addView(title, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        bar.addView(Button(this).apply { text = "Open in Chrome"; isAllCaps = false; setOnClickListener {
            try { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(if (isVault(web.url)) web.url else HOME))) } catch (_: Exception) {}
        } })
        bar.addView(Button(this).apply { text = "Done"; isAllCaps = false; setOnClickListener { finish() } })
        hint = TextView(this).apply {
            text = "Sign in, then tap SnapVault's export buttons (decks & collections, and match history). SNAP Stat catches each file. Tap Done when you have both."
            setTextColor(Color.parseColor("#D8D4F0")); textSize = 13f
            setBackgroundColor(Color.parseColor("#1E1A3D")); setPadding((12 * dp).toInt(), (6 * dp).toInt(), (12 * dp).toInt(), (6 * dp).toInt())
        }
        web = WebView(this)
        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        web.settings.setSupportMultipleWindows(true)
        web.settings.javaScriptCanOpenWindowsAutomatically = true
        CookieManager.getInstance().setAcceptCookie(true)
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true)
        web.addJavascriptInterface(VaultBridge(), "SnapStatVault")
        web.webChromeClient = object : WebChromeClient() {
            override fun onCreateWindow(view: WebView?, isDialog: Boolean, isUserGesture: Boolean, resultMsg: Message?): Boolean {
                val msg = resultMsg ?: return false
                val transport = msg.obj as? WebView.WebViewTransport ?: return false
                transport.webView = openPopup()
                msg.sendToTarget()
                return true
            }
            override fun onProgressChanged(view: WebView?, newProgress: Int) { if (newProgress >= 30) hook() }
        }
        web.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView?, url: String?) { hook() }
            override fun shouldOverrideUrlLoading(view: WebView?, req: WebResourceRequest?): Boolean = openOutside(req?.url)
        }
        // A file SnapVault hands over the ordinary way (a download) is fetched by its own page and passed to SNAP Stat
        web.setDownloadListener { url, _, contentDisposition, mime, _ ->
            if (isVault(web.url) && url != null) {
                val name = try { URLUtil.guessFileName(url, contentDisposition, mime) } catch (e: Exception) { "" }
                val call = "window.__ssvGet && window.__ssvGet(" + JSONObject.quote(url) + "," + JSONObject.quote(if (url.startsWith("http")) name else "") + ");"
                web.evaluateJavascript(HOOK + call, null)
            }
        }
        frame = FrameLayout(this)
        frame.addView(web, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        root.addView(bar, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        root.addView(hint, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        root.addView(frame, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        setContentView(root)
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, insets ->
            val b = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.ime() or WindowInsetsCompat.Type.displayCutout())
            v.setPadding(b.left, b.top, b.right, b.bottom)
            WindowInsetsCompat.CONSUMED
        }
        web.loadUrl(HOME)
    }

    /** A window the page opened (a sign-in), shown over SnapVault. It never gets the bridge, so nothing is taken from it. */
    @SuppressLint("SetJavaScriptEnabled")
    private fun openPopup(): WebView {
        closePopup()
        val pop = WebView(this)
        pop.settings.javaScriptEnabled = true
        pop.settings.domStorageEnabled = true
        pop.settings.javaScriptCanOpenWindowsAutomatically = true
        CookieManager.getInstance().setAcceptThirdPartyCookies(pop, true)
        pop.setBackgroundColor(Color.parseColor("#14112B"))
        popupLeft = false
        pop.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView?, req: WebResourceRequest?): Boolean = openOutside(req?.url)
            override fun onPageStarted(view: WebView?, url: String?, favicon: Bitmap?) {
                if (url != null && url.startsWith("http") && !isVault(url)) popupLeft = true
                if (popup === view) title.text = if (isVault(url)) "SnapVault" else "Sign in"
            }
            override fun onPageFinished(view: WebView?, url: String?) {
                // A sign-in that ends on SnapVault's own page inside the pop-up instead of closing it
                if (isVault(url) && popupLeft) main.postDelayed({
                    if (popup === view && isVault(view?.url)) { closePopup(); web.reload() }
                }, 4000)
            }
        }
        pop.webChromeClient = object : WebChromeClient() {
            override fun onCloseWindow(window: WebView?) { if (popup === window) closePopup() }
        }
        frame.addView(pop, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        popup = pop
        TrackerLog.add("SnapVault: opened a pop-up window (sign-in)")
        return pop
    }

    private fun closePopup() {
        val p = popup ?: return
        popup = null
        frame.removeView(p)
        title.text = "SnapVault"
        main.post { try { p.stopLoading(); p.destroy() } catch (_: Exception) {} }
    }

    inner class VaultBridge {
        @JavascriptInterface fun file(name: String, text: String) { main.post { keep(name, text) } }
        @JavascriptInterface fun failed(name: String) { main.post { say("Couldn't catch that file. Tap Open in Chrome, export there, then use Sync now in SNAP Stat.") } }
    }

    private fun say(msg: String) { try { Toast.makeText(this, msg, Toast.LENGTH_LONG).show() } catch (_: Exception) {} }

    /** Only SnapVault's two kinds of export are kept: a JSON file, or a table whose first line has "playedAt". */
    private fun keep(name: String, text: String) {
        if (!::web.isInitialized || !isVault(web.url)) return
        if (text.isEmpty() || text.length > MAX_CHARS) { say("That file is too big for SNAP Stat."); return }
        val t = text.trimStart('﻿', ' ', '\n', '\r', '\t')
        val isJson = t.startsWith("{")
        val isCsv = !isJson && t.lineSequence().firstOrNull()?.contains("playedAt", ignoreCase = true) == true
        if (!isJson && !isCsv) return
        if (!seen.add(text.hashCode())) return
        val clean = name.replace(Regex("[^A-Za-z0-9 ._()-]"), "").take(80)
        val shown = if (clean.isNotBlank()) clean else if (isCsv) "snapvault-matches.csv" else "snapvault-data.json"
        val env = JSONObject().put("snapstatSv", 1).put("name", shown).put("kind", if (isCsv) "csv" else "json").put("text", text)
        if (ShotQueue.addText(this, env.toString(), "svfile")) {
            caught++
            hint.text = "Caught $caught file${if (caught == 1) "" else "s"} (last: $shown). Tap Done and SNAP Stat brings ${if (caught == 1) "it" else "them"} in."
            say("SNAP Stat caught $shown")
            TrackerLog.add("SnapVault: caught an export (${if (isCsv) "matches" else "decks and collection"})")
        } else say("Couldn't save that file on the phone.")
    }

    @Deprecated("Deprecated in Java")
    @Suppress("DEPRECATION")
    override fun onBackPressed() {
        val p = popup
        if (p != null) { if (p.canGoBack()) p.goBack() else closePopup() }
        else if (web.canGoBack()) web.goBack()
        else super.onBackPressed()
    }

    override fun onResume() { super.onResume(); web.onResume(); popup?.onResume() }
    override fun onPause() { popup?.onPause(); web.onPause(); CookieManager.getInstance().flush(); super.onPause() }

    override fun onDestroy() {
        main.removeCallbacksAndMessages(null)
        try { popup?.destroy() } catch (_: Exception) {}
        popup = null
        try { web.destroy() } catch (_: Exception) {}
        super.onDestroy()
    }
}
