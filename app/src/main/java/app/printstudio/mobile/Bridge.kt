package app.printstudio.mobile

import android.app.Activity
import android.content.ContentValues
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.pdf.PdfRenderer
import android.media.ExifInterface
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.ParcelFileDescriptor
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.util.Base64
import android.content.res.Configuration
import android.view.HapticFeedbackConstants
import android.view.View
import android.webkit.JavascriptInterface
import android.webkit.WebView
import android.widget.Toast
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger

/** Файл, выбранный на телефоне (галерея, файлы, камера, «Поделиться», скачанный из базы). */
data class Item(val id: String, val uri: Uri, val name: String, val mime: String, var size: Long) {
    val isPdf get() = mime == "application/pdf" || name.lowercase().endsWith(".pdf")
    val isImage get() = mime.startsWith("image/") || Regex(".*\\.(jpe?g|png|webp|gif|bmp|heic|heif)$").matches(name.lowercase())
    fun json(): JSONObject = JSONObject().put("id", id).put("name", name).put("mime", mime).put("size", size)
        .put("kind", if (isPdf) "pdf" else if (isImage) "image" else "doc")
}

class Bridge(private val act: Activity, private val web: WebView) {
    private val prefs = act.getSharedPreferences("printstudio", 0)
    private val items = ConcurrentHashMap<String, Item>()
    private val seq = AtomicInteger(1)
    private val pool = Executors.newFixedThreadPool(4)
    private val netPool = Executors.newFixedThreadPool(2)
    private var ready = false
    private val pending = ArrayList<String>()
    private var pickCb: String? = null
    private var photoUri: Uri? = null

    companion object {
        const val REQ_PICK = 11
        const val REQ_CAM = 12
    }

    // ------------------------------------------------------------ JS-связь
    private fun js(code: String) {
        act.runOnUiThread {
            if (ready) web.evaluateJavascript(code, null) else pending.add(code)
        }
    }

    private fun cb(id: String?, json: String) {
        if (id != null) js("App._cb(${JSONObject.quote(id)}, $json)")
    }

    @JavascriptInterface
    fun ready() {
        act.runOnUiThread {
            ready = true
            for (c in pending) web.evaluateJavascript(c, null)
            pending.clear()
        }
    }

    @JavascriptInterface
    fun getPref(k: String): String = prefs.getString(k, "") ?: ""

    @JavascriptInterface
    fun setPref(k: String, v: String) {
        prefs.edit().putString(k, v).apply()
    }

    @JavascriptInterface
    fun device(): String = "${Build.MANUFACTURER.replaceFirstChar { it.uppercase() }} ${Build.MODEL}"

    @JavascriptInterface
    fun version(): String = try {
        act.packageManager.getPackageInfo(act.packageName, 0).versionName ?: ""
    } catch (e: Exception) {
        ""
    }

    /** Отклик вибрацией: tap, tick, long, success, error. Не требует разрешений. */
    @JavascriptInterface
    fun haptic(kind: String) {
        act.runOnUiThread {
            val c = when (kind) {
                "tick" -> if (Build.VERSION.SDK_INT >= 27) HapticFeedbackConstants.KEYBOARD_PRESS else HapticFeedbackConstants.VIRTUAL_KEY
                "long" -> HapticFeedbackConstants.LONG_PRESS
                "success" -> if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.CONFIRM else HapticFeedbackConstants.LONG_PRESS
                "error" -> if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.REJECT else HapticFeedbackConstants.LONG_PRESS
                else -> HapticFeedbackConstants.VIRTUAL_KEY
            }
            try {
                web.performHapticFeedback(c)
            } catch (e: Exception) {
            }
        }
    }

    /** Цвет строки состояния и навигации под тему приложения. */
    @JavascriptInterface
    fun setBars(color: String, dark: Boolean) {
        act.runOnUiThread {
            try {
                val c = Color.parseColor(color)
                act.window.statusBarColor = c
                act.window.navigationBarColor = c
                web.setBackgroundColor(c)
                var f = act.window.decorView.systemUiVisibility
                f = if (dark) f and View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR.inv() else f or View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
                if (Build.VERSION.SDK_INT >= 26)
                    f = if (dark) f and View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR.inv() else f or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
                act.window.decorView.systemUiVisibility = f
                prefs.edit().putString("_bars", "$color|$dark").apply()
            } catch (e: Exception) {
            }
        }
    }

    /** Включена ли тёмная тема в системе (WebView сам это не всегда сообщает). */
    @JavascriptInterface
    fun sysDark(): Boolean =
        (act.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES

    fun onSysTheme() = js("App.onSysTheme && App.onSysTheme()")

    @JavascriptInterface
    fun toast(msg: String) {
        act.runOnUiThread { Toast.makeText(act, msg, Toast.LENGTH_SHORT).show() }
    }

    @JavascriptInterface
    fun openUrl(url: String) {
        act.runOnUiThread {
            try {
                act.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
            } catch (e: Exception) {
                toast("Не удалось открыть ссылку")
            }
        }
    }

    // ------------------------------------------------------------ выбор файлов и камера
    /** kind: "images" — галерея, "files" — любые файлы. */
    @JavascriptInterface
    fun pick(kind: String, cbId: String) {
        pickCb = cbId
        act.runOnUiThread {
            val i: Intent
            if (kind == "images" && Build.VERSION.SDK_INT >= 33) {
                i = Intent("android.provider.action.PICK_IMAGES")
                i.putExtra("android.provider.extra.PICK_IMAGES_MAX", 100)
            } else {
                i = Intent(Intent.ACTION_OPEN_DOCUMENT)
                i.addCategory(Intent.CATEGORY_OPENABLE)
                if (kind == "images") i.type = "image/*" else {
                    i.type = "*/*"
                }
                i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
            }
            try {
                act.startActivityForResult(i, REQ_PICK)
            } catch (e: Exception) {
                cb(pickCb, "[]")
            }
        }
    }

    @JavascriptInterface
    fun camera(cbId: String) {
        pickCb = cbId
        act.runOnUiThread {
            try {
                val cv = ContentValues()
                cv.put(MediaStore.Images.Media.DISPLAY_NAME, "PrintStudio_${System.currentTimeMillis()}.jpg")
                cv.put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg")
                if (Build.VERSION.SDK_INT >= 29) cv.put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/PrintStudio")
                val u = act.contentResolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, cv)
                photoUri = u
                val i = Intent(MediaStore.ACTION_IMAGE_CAPTURE)
                i.putExtra(MediaStore.EXTRA_OUTPUT, u)
                i.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_READ_URI_PERMISSION)
                act.startActivityForResult(i, REQ_CAM)
            } catch (e: Exception) {
                toast("Камера недоступна: ${e.message}")
                cb(pickCb, "[]")
            }
        }
    }

    fun onResult(req: Int, res: Int, data: Intent?) {
        val id = pickCb
        pickCb = null
        if (req == REQ_PICK) {
            val uris = ArrayList<Uri>()
            if (res == Activity.RESULT_OK && data != null) {
                val clip = data.clipData
                if (clip != null) for (k in 0 until clip.itemCount) uris.add(clip.getItemAt(k).uri)
                else data.data?.let { uris.add(it) }
            }
            pool.execute { cb(id, register(uris).toString()) }
        } else if (req == REQ_CAM) {
            val u = photoUri
            photoUri = null
            if (res == Activity.RESULT_OK && u != null) pool.execute { cb(id, register(listOf(u)).toString()) }
            else {
                if (u != null) try {
                    act.contentResolver.delete(u, null, null)
                } catch (e: Exception) {
                }
                cb(id, "[]")
            }
        }
    }

    private fun register(uris: List<Uri>): JSONArray {
        val out = JSONArray()
        for (u in uris) {
            try {
                out.put(add(u).json())
            } catch (e: Exception) {
            }
        }
        return out
    }

    private fun add(u: Uri, nameHint: String? = null): Item {
        var name = nameHint ?: ""
        var size = -1L
        if (u.scheme == "file") {
            val f = File(u.path ?: "")
            if (name.isEmpty()) name = f.name
            size = f.length()
        } else {
            try {
                act.contentResolver.query(u, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c ->
                    if (c.moveToFirst()) {
                        if (name.isEmpty() && !c.isNull(0)) name = c.getString(0)
                        if (!c.isNull(1)) size = c.getLong(1)
                    }
                }
            } catch (e: Exception) {
            }
        }
        var mime = (if (u.scheme == "file") null else act.contentResolver.getType(u)) ?: ""
        if (name.isEmpty()) name = u.lastPathSegment?.substringAfterLast('/') ?: "file"
        if (mime.isEmpty()) mime = guessMime(name)
        if (!name.contains('.')) name += when {
            mime == "application/pdf" -> ".pdf"
            mime.startsWith("image/png") -> ".png"
            mime.startsWith("image/") -> ".jpg"
            else -> ""
        }
        val it = Item("i" + seq.getAndIncrement(), u, name, mime, size)
        items[it.id] = it
        return it
    }

    private fun guessMime(name: String): String {
        val n = name.lowercase()
        return when {
            n.endsWith(".pdf") -> "application/pdf"
            n.endsWith(".png") -> "image/png"
            n.endsWith(".jpg") || n.endsWith(".jpeg") -> "image/jpeg"
            n.endsWith(".webp") -> "image/webp"
            n.endsWith(".heic") || n.endsWith(".heif") -> "image/heic"
            n.endsWith(".docx") -> "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            n.endsWith(".txt") -> "text/plain"
            else -> "application/octet-stream"
        }
    }

    fun item(id: String): Item? = items[id]

    fun open(u: Uri): InputStream = act.contentResolver.openInputStream(u) ?: throw IllegalStateException("нет доступа к файлу")

    fun incoming(uris: List<Uri>) {
        pool.execute { js("App.onShared(${register(uris)})") }
    }

    fun incomingText(text: String) {
        js("App.onSharedText(${JSONObject.quote(text)})")
    }

    fun pairLink(u: Uri) {
        val o = JSONObject().put("host", u.getQueryParameter("h") ?: "").put("port", u.getQueryParameter("p") ?: "")
            .put("token", u.getQueryParameter("t") ?: "")
        js("App.onPairLink($o)")
    }

    @JavascriptInterface
    fun forget(id: String) {
        items.remove(id)
    }

    // ------------------------------------------------------------ миниатюры и изображения
    @JavascriptInterface
    fun thumb(id: String, size: Int, cbId: String) {
        pool.execute {
            val it = items[id]
            val r = try {
                if (it == null) null else dataUrl(bitmapOf(it, size), 72)
            } catch (e: Throwable) {
                null
            }
            cb(cbId, if (r == null) "null" else JSONObject.quote(r))
        }
    }

    /** Картинка для редактора документа (обрезка по углам в JS). */
    @JavascriptInterface
    fun imageData(id: String, max: Int, cbId: String) {
        pool.execute {
            val it = items[id]
            val r = try {
                if (it == null) null else dataUrl(bitmapOf(it, max), 90)
            } catch (e: Throwable) {
                null
            }
            cb(cbId, if (r == null) "null" else JSONObject.quote(r))
        }
    }

    private fun dataUrl(b: Bitmap?, q: Int): String? {
        if (b == null) return null
        val bo = ByteArrayOutputStream()
        b.compress(Bitmap.CompressFormat.JPEG, q, bo)
        b.recycle()
        return "data:image/jpeg;base64," + Base64.encodeToString(bo.toByteArray(), Base64.NO_WRAP)
    }

    fun bitmapOf(it: Item, max: Int): Bitmap? {
        if (it.isPdf) return pdfPage(it, 0, max)
        if (!it.isImage) return null
        return decodeImage(it.uri, max)
    }

    fun decodeImage(u: Uri, max: Int): Bitmap? {
        val o = BitmapFactory.Options()
        o.inJustDecodeBounds = true
        open(u).use { BitmapFactory.decodeStream(it, null, o) }
        if (o.outWidth <= 0) return null
        var s = 1
        while (o.outWidth / (s * 2) >= max || o.outHeight / (s * 2) >= max) s *= 2
        val o2 = BitmapFactory.Options()
        o2.inSampleSize = s
        var b = open(u).use { BitmapFactory.decodeStream(it, null, o2) } ?: return null
        val rot = try {
            open(u).use {
                when (ExifInterface(it).getAttributeInt(ExifInterface.TAG_ORIENTATION, 1)) {
                    ExifInterface.ORIENTATION_ROTATE_90 -> 90f
                    ExifInterface.ORIENTATION_ROTATE_180 -> 180f
                    ExifInterface.ORIENTATION_ROTATE_270 -> 270f
                    else -> 0f
                }
            }
        } catch (e: Exception) {
            0f
        }
        val k = minOf(1f, max.toFloat() / maxOf(b.width, b.height))
        if (rot != 0f || k < 1f) {
            val m = Matrix()
            m.postScale(k, k)
            m.postRotate(rot)
            val nb = Bitmap.createBitmap(b, 0, 0, b.width, b.height, m, true)
            if (nb != b) b.recycle()
            b = nb
        }
        return b
    }

    /** Открыть PDF для PdfRenderer (нужен перематываемый файл — при необходимости копируем в кэш). */
    fun pdfDescriptor(it: Item): ParcelFileDescriptor {
        if (it.uri.scheme == "file") return ParcelFileDescriptor.open(File(it.uri.path!!), ParcelFileDescriptor.MODE_READ_ONLY)
        try {
            val fd = act.contentResolver.openFileDescriptor(it.uri, "r")
            if (fd != null) return fd
        } catch (e: Exception) {
        }
        val f = File(act.cacheDir, "pdf_${it.id}.pdf")
        if (!f.exists()) open(it.uri).use { inp -> FileOutputStream(f).use { inp.copyTo(it) } }
        return ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY)
    }

    fun pdfPage(it: Item, index: Int, max: Int): Bitmap? {
        pdfDescriptor(it).use { fd ->
            PdfRenderer(fd).use { r ->
                if (index >= r.pageCount) return null
                r.openPage(index).use { p ->
                    val k = max.toFloat() / maxOf(p.width, p.height)
                    val b = Bitmap.createBitmap(maxOf(1, (p.width * k).toInt()), maxOf(1, (p.height * k).toInt()), Bitmap.Config.ARGB_8888)
                    b.eraseColor(Color.WHITE)
                    p.render(b, null, null, PdfRenderer.Page.RENDER_MODE_FOR_PRINT)
                    return b
                }
            }
        }
    }

    fun pdfPageCount(it: Item): Int = try {
        pdfDescriptor(it).use { fd -> PdfRenderer(fd).use { r -> r.pageCount } }
    } catch (e: Exception) {
        0
    }

    /** Сохранить готовую страницу документа (JPEG из редактора) как новый файл. */
    @JavascriptInterface
    fun saveData(dataUrl: String, name: String): String {
        val b64 = dataUrl.substringAfter("base64,")
        val dir = File(act.cacheDir, "scans")
        dir.mkdirs()
        val f = File(dir, name.replace('/', '_'))
        FileOutputStream(f).use { it.write(Base64.decode(b64, Base64.DEFAULT)) }
        return add(Uri.fromFile(f), f.name).json().toString()
    }

    // ------------------------------------------------------------ сеть: ПК
    @JavascriptInterface
    fun discover(cbId: String) {
        netPool.execute { cb(cbId, Discovery.find(act).toString()) }
    }

    /** Обычный запрос к ПК (JSON). Ответ: {status, body}. */
    @JavascriptInterface
    fun http(method: String, url: String, token: String, body: String, timeoutMs: Int, cbId: String) {
        netPool.execute {
            val out = JSONObject()
            try {
                val c = URL(url).openConnection() as HttpURLConnection
                c.requestMethod = method
                c.connectTimeout = minOf(timeoutMs, 4000)
                c.readTimeout = timeoutMs
                if (token.isNotEmpty()) c.setRequestProperty("X-Token", token)
                if (method == "POST") {
                    val b = body.toByteArray(Charsets.UTF_8)
                    c.doOutput = true
                    c.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                    c.setFixedLengthStreamingMode(b.size)
                    c.outputStream.use { it.write(b) }
                }
                val code = c.responseCode
                val s = (if (code < 400) c.inputStream else c.errorStream)?.use { it.readBytes().toString(Charsets.UTF_8) } ?: ""
                out.put("status", code).put("body", s)
                c.disconnect()
            } catch (e: Exception) {
                out.put("status", 0).put("body", "").put("error", e.message ?: e.javaClass.simpleName)
            }
            cb(cbId, out.toString())
        }
    }

    /** Отправка файлов в общую базу. Прогресс: App._progress(cb, номер, доля). Итог: {paths:[], errors:[]} */
    @JavascriptInterface
    fun upload(idsJson: String, base: String, token: String, dir: String, cbId: String) {
        netPool.execute {
            val ids = JSONArray(idsJson)
            val paths = JSONArray()
            val errors = JSONArray()
            for (k in 0 until ids.length()) {
                val it = items[ids.getString(k)]
                if (it == null) {
                    errors.put("файл не найден"); continue
                }
                try {
                    paths.put(uploadOne(it, base, token, dir) { f ->
                        js("App._progress(${JSONObject.quote(cbId)}, $k, $f)")
                    })
                } catch (e: Exception) {
                    errors.put("${it.name}: ${e.message}")
                }
            }
            cb(cbId, JSONObject().put("paths", paths).put("errors", errors).toString())
        }
    }

    private fun uploadOne(it: Item, base: String, token: String, dir: String, progress: (Float) -> Unit): String {
        var src = it
        var tmp: File? = null
        if (it.size < 0) {                     // размер неизвестен — копируем в кэш, сервер ждёт Content-Length
            tmp = File(act.cacheDir, "up_${it.id}")
            open(it.uri).use { inp -> FileOutputStream(tmp).use { inp.copyTo(it) } }
            src = it.copy(uri = Uri.fromFile(tmp), size = tmp.length())
        }
        try {
            val url = "$base/api/upload?dir=" + URLEncoder.encode(dir, "UTF-8")
            val c = URL(url).openConnection() as HttpURLConnection
            c.requestMethod = "POST"
            c.doOutput = true
            c.connectTimeout = 5000
            c.readTimeout = 120000
            c.setRequestProperty("X-Token", token)
            c.setRequestProperty("X-Name", URLEncoder.encode(src.name, "UTF-8").replace("+", "%20"))
            c.setRequestProperty("Content-Type", "application/octet-stream")
            c.setFixedLengthStreamingMode(src.size)
            var sent = 0L
            var last = 0L
            val inp = if (src.uri.scheme == "file") File(src.uri.path!!).inputStream() else open(src.uri)
            inp.use { i ->
                c.outputStream.use { o ->
                    val buf = ByteArray(64 * 1024)
                    while (true) {
                        val n = i.read(buf)
                        if (n < 0) break
                        o.write(buf, 0, n)
                        sent += n
                        val now = System.currentTimeMillis()
                        if (now - last > 150) {
                            last = now
                            progress(sent.toFloat() / maxOf(1L, src.size))
                        }
                    }
                }
            }
            val code = c.responseCode
            val body = (if (code < 400) c.inputStream else c.errorStream)?.use { it.readBytes().toString(Charsets.UTF_8) } ?: ""
            c.disconnect()
            val j = try {
                JSONObject(body)
            } catch (e: Exception) {
                JSONObject()
            }
            if (code != 200) throw IllegalStateException(j.optString("error", "ошибка $code"))
            progress(1f)
            return j.getString("path")
        } finally {
            tmp?.delete()
        }
    }

    /** Скачать файл из базы в «Загрузки/PrintStudio». Ответ — Item (можно печатать с телефона, открыть, поделиться). */
    @JavascriptInterface
    fun download(base: String, token: String, rel: String, name: String, cbId: String) {
        netPool.execute {
            try {
                val c = URL("$base/api/file?f=" + URLEncoder.encode(rel, "UTF-8")).openConnection() as HttpURLConnection
                c.setRequestProperty("X-Token", token)
                c.connectTimeout = 5000
                c.readTimeout = 120000
                if (c.responseCode != 200) throw IllegalStateException("ошибка ${c.responseCode}")
                val mime = guessMime(name)
                val u: Uri
                if (Build.VERSION.SDK_INT >= 29) {
                    val cv = ContentValues()
                    cv.put(MediaStore.MediaColumns.DISPLAY_NAME, name)
                    cv.put(MediaStore.MediaColumns.MIME_TYPE, mime)
                    cv.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/PrintStudio")
                    u = act.contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv)
                        ?: throw IllegalStateException("нет доступа к «Загрузкам»")
                    act.contentResolver.openOutputStream(u)!!.use { o -> c.inputStream.use { it.copyTo(o) } }
                } else {
                    val d = File(act.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), "PrintStudio")
                    d.mkdirs()
                    val f = File(d, name)
                    FileOutputStream(f).use { o -> c.inputStream.use { it.copyTo(o) } }
                    u = Uri.fromFile(f)
                }
                c.disconnect()
                val it = add(u, name)
                cb(cbId, JSONObject().put("ok", true).put("item", it.json()).toString())
            } catch (e: Exception) {
                cb(cbId, JSONObject().put("ok", false).put("error", e.message ?: "ошибка").toString())
            }
        }
    }

    @JavascriptInterface
    fun openItem(id: String) {
        val it = items[id] ?: return
        act.runOnUiThread {
            try {
                if (it.uri.scheme == "file") throw IllegalStateException()
                val i = Intent(Intent.ACTION_VIEW)
                i.setDataAndType(it.uri, it.mime)
                i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                act.startActivity(i)
            } catch (e: Exception) {
                toast("Нет приложения, чтобы открыть этот файл")
            }
        }
    }

    // ------------------------------------------------------------ печать прямо с телефона
    @JavascriptInterface
    fun printLocal(idsJson: String, optsJson: String) {
        val ids = JSONArray(idsJson)
        val list = (0 until ids.length()).mapNotNull { items[ids.getString(it)] }
        if (list.isEmpty()) return
        val o = JSONObject(optsJson)
        act.runOnUiThread {
            try {
                LocalPrint.print(act, this, list, o.optString("template", "a4"), o.optBoolean("gray", false),
                    o.optInt("copies", 1))
            } catch (e: Exception) {
                toast("Печать недоступна: ${e.message}")
            }
        }
    }
}
