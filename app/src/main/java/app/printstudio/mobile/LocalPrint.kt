package app.printstudio.mobile

import android.app.Activity
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.ColorMatrix
import android.graphics.ColorMatrixColorFilter
import android.graphics.Paint
import android.graphics.RectF
import android.os.Bundle
import android.os.CancellationSignal
import android.os.ParcelFileDescriptor
import android.print.PageRange
import android.print.PrintAttributes
import android.print.PrintDocumentAdapter
import android.print.PrintDocumentInfo
import android.print.PrintManager
import android.print.pdf.PrintedPdfDocument
import java.io.FileOutputStream

/** Печать прямо с телефона через системную службу печати Android (Canon PRINT / Mopria / встроенная). */
object LocalPrint {
    /** Источник одной картинки на листе: фото или страница PDF. */
    class Src(val item: Item, val page: Int)

    fun print(act: Activity, bridge: Bridge, list: List<Item>, template: String, gray: Boolean, copies: Int) {
        val pm = act.getSystemService(Context.PRINT_SERVICE) as PrintManager
        val title = list.first().name + if (list.size > 1) " и ещё ${list.size - 1}" else ""
        val attrs = PrintAttributes.Builder()
            .setMediaSize(if (template == "10x15") PrintAttributes.MediaSize.NA_INDEX_4X6 else PrintAttributes.MediaSize.ISO_A4)
            .setColorMode(if (gray) PrintAttributes.COLOR_MODE_MONOCHROME else PrintAttributes.COLOR_MODE_COLOR)
            .build()
        val adapter = if (list.size == 1 && list[0].isPdf && !gray) PdfPassAdapter(bridge, list[0])
        else ImagesAdapter(act, bridge, list, template, gray)
        pm.print("PrintStudio: $title", adapter, attrs)
    }

    /** PDF как есть — без пересжатия. */
    class PdfPassAdapter(private val bridge: Bridge, private val item: Item) : PrintDocumentAdapter() {
        override fun onLayout(old: PrintAttributes?, new: PrintAttributes, cancel: CancellationSignal?,
                              cb: LayoutResultCallback, extras: Bundle?) {
            if (cancel?.isCanceled == true) {
                cb.onLayoutCancelled(); return
            }
            cb.onLayoutFinished(PrintDocumentInfo.Builder(item.name).setContentType(PrintDocumentInfo.CONTENT_TYPE_DOCUMENT)
                .setPageCount(bridge.pdfPageCount(item)).build(), true)
        }

        override fun onWrite(pages: Array<out PageRange>, dest: ParcelFileDescriptor, cancel: CancellationSignal?,
                             cb: WriteResultCallback) {
            try {
                bridge.open(item.uri).use { i -> FileOutputStream(dest.fileDescriptor).use { i.copyTo(it) } }
                cb.onWriteFinished(arrayOf(PageRange.ALL_PAGES))
            } catch (e: Exception) {
                cb.onWriteFailed(e.message)
            }
        }
    }

    /** Фото и страницы PDF, разложенные по шаблону: A4 целиком, 10×15, 2 или 4 на A4. */
    class ImagesAdapter(private val ctx: Context, private val bridge: Bridge, list: List<Item>,
                        private val template: String, private val gray: Boolean) : PrintDocumentAdapter() {
        private val srcs = ArrayList<Src>()
        private var attrs: PrintAttributes? = null
        private val per = when (template) {
            "2a4" -> 2; "4a4" -> 4; else -> 1
        }

        init {
            for (it in list) {
                if (it.isPdf) for (p in 0 until bridge.pdfPageCount(it)) srcs.add(Src(it, p))
                else if (it.isImage) srcs.add(Src(it, 0))
            }
            if (per > 1 && srcs.size == 1) repeat(per - 1) { srcs.add(srcs[0]) }
        }

        private fun sheets() = maxOf(1, (srcs.size + per - 1) / per)

        override fun onLayout(old: PrintAttributes?, new: PrintAttributes, cancel: CancellationSignal?,
                              cb: LayoutResultCallback, extras: Bundle?) {
            if (cancel?.isCanceled == true) {
                cb.onLayoutCancelled(); return
            }
            attrs = new
            cb.onLayoutFinished(PrintDocumentInfo.Builder("PrintStudio.pdf")
                .setContentType(if (template == "a4") PrintDocumentInfo.CONTENT_TYPE_DOCUMENT else PrintDocumentInfo.CONTENT_TYPE_PHOTO)
                .setPageCount(sheets()).build(), true)
        }

        override fun onWrite(pages: Array<out PageRange>, dest: ParcelFileDescriptor, cancel: CancellationSignal?,
                             cb: WriteResultCallback) {
            val doc = PrintedPdfDocument(ctx, attrs!!)
            try {
                val paint = Paint(Paint.FILTER_BITMAP_FLAG or Paint.ANTI_ALIAS_FLAG)
                if (gray) paint.colorFilter = ColorMatrixColorFilter(ColorMatrix().apply { setSaturation(0f) })
                for (s in 0 until sheets()) {
                    if (cancel?.isCanceled == true) {
                        cb.onWriteCancelled(); doc.close(); return
                    }
                    if (!inRanges(s, pages)) continue
                    val page = doc.startPage(s)
                    draw(page.canvas, s, paint)
                    doc.finishPage(page)
                }
                FileOutputStream(dest.fileDescriptor).use { doc.writeTo(it) }
                cb.onWriteFinished(pages)
            } catch (e: Throwable) {
                cb.onWriteFailed(e.message)
            } finally {
                doc.close()
            }
        }

        private fun inRanges(i: Int, pages: Array<out PageRange>) =
            pages.any { it == PageRange.ALL_PAGES || (i >= it.start && i <= it.end) }

        private fun draw(c: Canvas, sheet: Int, paint: Paint) {
            val w = c.width.toFloat()
            val h = c.height.toFloat()
            val mm = 72f / 25.4f
            val photo = template == "10x15"
            val m = if (photo) 0f else 5 * mm
            val g = 4 * mm
            val cols = if (per == 4) 2 else 1
            val rows = if (per == 1) 1 else 2
            val cw = (w - 2 * m - (cols - 1) * g) / cols
            val ch = (h - 2 * m - (rows - 1) * g) / rows
            for (k in 0 until per) {
                val j = sheet * per + k
                if (j >= srcs.size) break
                val r = k / cols
                val col = k % cols
                val box = RectF(m + col * (cw + g), m + r * (ch + g), m + col * (cw + g) + cw, m + r * (ch + g) + ch)
                val longSide = (maxOf(box.width(), box.height()) / 72f * 220f).toInt().coerceIn(600, 2600)
                val src = srcs[j]
                val b = (if (src.item.isPdf) bridge.pdfPage(src.item, src.page, longSide) else bridge.decodeImage(src.item.uri, longSide)) ?: continue
                val bmp = if ((b.width > b.height) != (box.width() > box.height()) && per == 1 && !src.item.isPdf) rotate(b) else b
                val fill = photo || per > 1
                place(c, bmp, box, fill, paint)
                bmp.recycle()
            }
        }

        private fun rotate(b: Bitmap): Bitmap {
            val m = android.graphics.Matrix()
            m.postRotate(90f)
            val n = Bitmap.createBitmap(b, 0, 0, b.width, b.height, m, true)
            if (n != b) b.recycle()
            return n
        }

        private fun place(c: Canvas, b: Bitmap, box: RectF, fill: Boolean, paint: Paint) {
            val k = if (fill) maxOf(box.width() / b.width, box.height() / b.height) else minOf(box.width() / b.width, box.height() / b.height)
            val dw = b.width * k
            val dh = b.height * k
            val dst = RectF(box.centerX() - dw / 2, box.centerY() - dh / 2, box.centerX() + dw / 2, box.centerY() + dh / 2)
            c.save()
            c.clipRect(box)
            c.drawBitmap(b, null, dst, paint)
            c.restore()
        }
    }
}
