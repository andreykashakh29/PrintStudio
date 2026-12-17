package app.printstudio.mobile

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Parcelable
import android.view.View
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient

/** Оболочка: интерфейс — HTML/JS из assets/www, всё «железное» (файлы, камера, сеть, печать) — в Bridge. */
class MainActivity : Activity() {
    lateinit var web: WebView
    lateinit var bridge: Bridge

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // цвет фона до загрузки интерфейса — как в прошлый раз (без белой вспышки в тёмной теме)
        val saved = getSharedPreferences("printstudio", 0).getString("_bars", null)?.split("|")
        val night = (resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES
        val dark = saved?.getOrNull(1)?.toBoolean() ?: night
        val bg = try { Color.parseColor(saved?.getOrNull(0) ?: if (dark) "#0A0B12" else "#F3F4FA") } catch (e: Exception) { Color.parseColor("#F3F4FA") }
        window.statusBarColor = bg
        window.navigationBarColor = bg
        var flags = 0
        if (!dark) flags = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
        window.decorView.systemUiVisibility = flags
        web = WebView(this)
        web.setBackgroundColor(bg)
        setContentView(web)
        val s = web.settings
        s.javaScriptEnabled = true
        s.domStorageEnabled = true
        s.allowFileAccess = true
        s.mediaPlaybackRequiresUserGesture = false
        s.textZoom = 100
        bridge = Bridge(this, web)
        web.addJavascriptInterface(bridge, "Native")
        web.webChromeClient = WebChromeClient()
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val u = request.url
                if (u.scheme == "file") return false
                try {
                    startActivity(Intent(Intent.ACTION_VIEW, u))
                } catch (e: Exception) {
                }
                return true
            }
        }
        web.loadUrl("file:///android_asset/www/index.html")
        handleIntent(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent)
    }

    @Suppress("DEPRECATION")
    private fun handleIntent(i: Intent?) {
        if (i == null) return
        when (i.action) {
            Intent.ACTION_SEND -> {
                val u = i.getParcelableExtra<Parcelable>(Intent.EXTRA_STREAM) as? Uri
                if (u != null) bridge.incoming(listOf(u))
                else {
                    val text = i.getStringExtra(Intent.EXTRA_TEXT)
                    if (!text.isNullOrBlank()) bridge.incomingText(text)
                }
            }
            Intent.ACTION_SEND_MULTIPLE -> {
                val list = i.getParcelableArrayListExtra<Parcelable>(Intent.EXTRA_STREAM)
                val uris = list?.mapNotNull { it as? Uri } ?: emptyList()
                if (uris.isNotEmpty()) bridge.incoming(uris)
            }
            Intent.ACTION_VIEW -> {
                val d = i.data ?: return
                if (d.scheme == "printstudio") bridge.pairLink(d)
                else bridge.incoming(listOf(d))
            }
        }
        i.action = null
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        bridge.onSysTheme()
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        bridge.onResult(requestCode, resultCode, data)
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        web.evaluateJavascript("window.App ? App.back() : false") { r ->
            if (r != "true") finish()
        }
    }
}
