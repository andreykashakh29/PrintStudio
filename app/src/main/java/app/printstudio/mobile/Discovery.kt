package app.printstudio.mobile

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.Socket
import java.net.URL
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** Поиск компьютеров с PrintStudio в Wi-Fi: широковещательный вопрос, а если роутер его режет — обход подсети. */
object Discovery {
    private const val UDP_PORT = 48765
    private val HTTP_PORTS = intArrayOf(8765, 8766)

    fun find(ctx: Context): JSONArray {
        val found = ConcurrentHashMap<String, JSONObject>()
        try {
            udp(found)
        } catch (e: Exception) {
        }
        if (found.isEmpty()) scan(found)
        val out = JSONArray()
        for (o in found.values) out.put(o)
        return out
    }

    private fun localAddrs(): List<Pair<Inet4Address, InetAddress?>> {
        val res = ArrayList<Pair<Inet4Address, InetAddress?>>()
        for (ni in NetworkInterface.getNetworkInterfaces()?.toList() ?: emptyList()) {
            if (!ni.isUp || ni.isLoopback) continue
            for (ia in ni.interfaceAddresses) {
                val a = ia.address
                if (a is Inet4Address && a.isSiteLocalAddress) res.add(Pair(a, ia.broadcast))
            }
        }
        return res
    }

    private fun udp(found: ConcurrentHashMap<String, JSONObject>) {
        DatagramSocket().use { s ->
            s.broadcast = true
            s.soTimeout = 250
            val ask = "PRINTSTUDIO?".toByteArray()
            val targets = ArrayList<InetAddress>()
            targets.add(InetAddress.getByName("255.255.255.255"))
            for ((_, b) in localAddrs()) if (b != null) targets.add(b)
            val end = System.currentTimeMillis() + 1600
            var sentAt = 0L
            val buf = ByteArray(1024)
            while (System.currentTimeMillis() < end) {
                if (System.currentTimeMillis() - sentAt > 500) {
                    sentAt = System.currentTimeMillis()
                    for (t in targets) try {
                        s.send(DatagramPacket(ask, ask.size, t, UDP_PORT))
                    } catch (e: Exception) {
                    }
                }
                try {
                    val p = DatagramPacket(buf, buf.size)
                    s.receive(p)
                    val o = JSONObject(String(p.data, 0, p.length, Charsets.UTF_8))
                    if (o.optString("app") == "PrintStudio") {
                        val ip = p.address.hostAddress ?: o.optString("ip")
                        o.put("ip", ip)
                        found[ip] = o
                    }
                } catch (e: Exception) {
                }
            }
        }
    }

    private fun scan(found: ConcurrentHashMap<String, JSONObject>) {
        val mine = localAddrs().map { it.first }
        if (mine.isEmpty()) return
        val ex = Executors.newFixedThreadPool(48)
        for (me in mine) {
            val b = me.address
            for (last in 1..254) {
                if (last == (b[3].toInt() and 0xff)) continue
                val ip = "${b[0].toInt() and 0xff}.${b[1].toInt() and 0xff}.${b[2].toInt() and 0xff}.$last"
                ex.execute {
                    for (port in HTTP_PORTS) {
                        try {
                            Socket().use { it.connect(InetSocketAddress(ip, port), 300) }
                            val c = URL("http://$ip:$port/api/hello").openConnection() as HttpURLConnection
                            c.connectTimeout = 800
                            c.readTimeout = 1500
                            val o = JSONObject(c.inputStream.use { it.readBytes().toString(Charsets.UTF_8) })
                            c.disconnect()
                            if (o.optString("app") == "PrintStudio") {
                                o.put("ip", ip).put("port", port)
                                found[ip] = o
                                break
                            }
                        } catch (e: Exception) {
                        }
                    }
                }
            }
        }
        ex.shutdown()
        ex.awaitTermination(12, TimeUnit.SECONDS)
    }
}
