import java.io.DataInputStream
import java.io.File
import tipa.nowcast.Nowcast

/** Reads pictures (size, then ARGB) and a list of slots, writes what the phone would compute. */
fun main(args: Array<String>) {
    val dir = File(args[0])
    if (args[1] == "combined") {
        val (now, before) = args.drop(2).map { name ->
            DataInputStream(File(dir, name).inputStream().buffered()).use { s ->
                val w = s.readInt()
                val h = s.readInt()
                Nowcast.decodeCombined(IntArray(w * h) { s.readInt() }, w, h)
            }
        }
        File(dir, "combined.bin").writeBytes(now)
        File(dir, "clean.bin").writeBytes(Nowcast.clean(now, before))
        return
    }
    val slots = args.drop(1).map { name ->
        if (name == "-") null else DataInputStream(File(dir, name).inputStream().buffered()).use { s ->
            val w = s.readInt()
            val h = s.readInt()
            val argb = IntArray(w * h) { s.readInt() }
            val t = System.nanoTime()
            Nowcast.decode(argb, w, h).also { println("decode ${(System.nanoTime() - t) / 1000000} ms") }
        }
    }
    slots.last()!!.let { File(dir, "last.bin").writeBytes(it) }
    var r: Nowcast.Result? = null
    repeat(3) {
        val t = System.nanoTime()
        r = Nowcast.forecast(slots)
        println("forecast ${(System.nanoTime() - t) / 1000000} ms")
    }
    File(dir, "forecast.bin").writeBytes(r!!.forecast)
    File(dir, "map.bin").writeBytes(r!!.map)
    var calls = 0
    check(Nowcast.forecast(slots) { ++calls > 5 } == null || slots.count { it != null } == 1) { "stop was ignored" }
}
