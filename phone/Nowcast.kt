package tipa.nowcast

import kotlin.math.*

/**
 * Forecast the next hour of rain on the phone, from the public IMS radar pictures.
 *
 * The same steps as engine/radar.py, motion.py, forecast.py and amount.py, and the same answer: tests/test_phone.py
 * compares the two. Change both together. No Android or library dependencies.
 */
object Nowcast {
    const val SIZE = 576
    const val PAST = 7
    const val STEPS = 12
    const val NO_DATA = 255
    const val NORTH = 34.5318966
    const val SOUTH = 29.4468657
    const val WEST = 31.7662932
    const val EAST = 37.8648132

    private const val HALF = SIZE / 2
    private const val WET = 0.1f
    private const val REACH = 8
    private const val SHIFTS = 2 * REACH + 1
    private const val BLOCK = 48
    private const val SIDE = SIZE / BLOCK - 1
    private const val SPREAD = 60.0
    private const val BACK = 3

    /** [forecast] is 2 x 13 x 288 x 288 and [map] is 19 x 576 x 576, as in the README. */
    class Result(val forecast: ByteArray, val map: ByteArray)

    // ---- Picture to rain

    private val SCALE_MM = doubleArrayOf(
        0.1, 0.2, 0.7, 1.2, 2.0, 4.0, 6.0, 9.0, 13.0, 18.0, 24.0, 30.0, 40.0, 50.0, 100.0, 200.0)
    private val SCALE_RGB = intArrayOf(
        0x0165EF, 0x00C3C9, 0x00A09B, 0x008C4D, 0x00B02C, 0x01D31C, 0x12F218, 0x7CFF21,
        0xFEFD19, 0xFFCF00, 0xFFA800, 0xFF7D01, 0xFB3F00, 0xE10A12, 0xD00078, 0xFF00FE)

    /** mm/h of one colour: the nearest point on the line that joins the colours of the scale. */
    private fun rate(rgb: Int): Float {
        var best = Double.MAX_VALUE
        var mm = 0.0
        for (i in 0 until SCALE_RGB.size - 1) {
            var dot = 0.0
            var length = 0.0
            for (s in intArrayOf(16, 8, 0)) {
                val from = SCALE_RGB[i] shr s and 255
                val step = (SCALE_RGB[i + 1] shr s and 255) - from
                dot += ((rgb shr s and 255) - from) * step.toDouble()
                length += step.toDouble() * step
            }
            val t = (dot / length).coerceIn(0.0, 1.0)
            var far = 0.0
            for (s in intArrayOf(16, 8, 0)) {
                val from = SCALE_RGB[i] shr s and 255
                val step = (SCALE_RGB[i + 1] shr s and 255) - from
                val d = from + step * t - (rgb shr s and 255)
                far += d * d
            }
            if (far < best) {
                best = far
                mm = exp(ln(SCALE_MM[i]) + t * (ln(SCALE_MM[i + 1]) - ln(SCALE_MM[i])))
            }
        }
        return mm.toFloat()
    }

    /**
     * One regular radar picture to SIZE x SIZE bytes, 0 where it is dry. Keep these bytes instead of the picture.
     * [argb] holds the pixels without premultiplied alpha, row by row, as Bitmap.getPixels gives them.
     */
    fun decode(argb: IntArray, width: Int, height: Int): ByteArray {
        require(width >= SIZE && height >= SIZE && argb.size >= width * height) { "unexpected picture size" }
        val known = HashMap<Int, Float>()
        val sum = DoubleArray(SIZE * SIZE)
        val row = DoubleArray(SIZE)
        for (y in 0 until height) {
            row.fill(0.0)
            var any = false
            for (x in 0 until width) {
                val p = argb[y * width + x]
                if (p ushr 24 < 128) continue
                any = true
                val mm = known.getOrPut(p and 0xFFFFFF) { rate(p and 0xFFFFFF) }
                spread(x, width) { cell, part -> row[cell] += mm * part }
            }
            if (any) spread(y, height) { cell, part ->
                for (c in 0 until SIZE) sum[cell * SIZE + c] += row[c] * part
            }
        }
        return ByteArray(SIZE * SIZE) { code(sum[it].toFloat()) }
    }

    /** The cells that pixel [p] of [pixels] falls in, with the share of the cell that it covers. */
    private inline fun spread(p: Int, pixels: Int, add: (Int, Double) -> Unit) {
        val scale = SIZE.toDouble() / pixels
        val from = p * scale
        val to = (p + 1) * scale
        val cell = min(from.toInt(), SIZE - 1)
        val edge = min(to, cell + 1.0)
        add(cell, edge - from)
        if (to > edge && cell + 1 < SIZE) add(cell + 1, to - edge)
    }

    // ---- The combined radar, for when the regular one is down

    /** Width and height of the combined picture. */
    const val COMBINED = 1122
    private const val REACH_CLEAN = 10

    /**
     * One combined radar picture to the same bytes as [decode]. Show it with its age, and only after [clean].
     * It is not good enough for a forecast or an alert; see engine/combined.py.
     */
    fun decodeCombined(argb: IntArray, width: Int, height: Int): ByteArray {
        require(width == COMBINED && height == COMBINED && argb.size >= width * height) { "unexpected picture size" }
        val known = HashMap<Int, Float>()
        fun mm(row: Int, col: Int): Double {
            val p = argb[row * width + col]
            return if (p ushr 24 < 128) 0.0 else known.getOrPut(p and 0xFFFFFF) { rate(p and 0xFFFFFF) }.toDouble()
        }
        val lat0 = Math.toRadians(32.007)
        val lon0 = Math.toRadians(34.814)
        val top = asinh(tan(Math.toRadians(NORTH)))
        val bottom = asinh(tan(Math.toRadians(SOUTH)))
        val out = ByteArray(SIZE * SIZE)
        for (r in 0 until SIZE) {
            val lat = atan(sinh(top + (bottom - top) * (r + 0.5) / SIZE))
            for (c in 0 until SIZE) {
                val d = Math.toRadians(WEST + (EAST - WEST) * (c + 0.5) / SIZE) - lon0
                val far = acos((sin(lat0) * sin(lat) + cos(lat0) * cos(lat) * cos(d)).coerceIn(-1.0, 1.0))
                val k = 6371.0 * far / max(sin(far), 1e-9) / 0.5
                val x = k * cos(lat) * sin(d)
                val y = k * (cos(lat0) * sin(lat) - sin(lat0) * cos(lat) * cos(d)) - 2.4 / 0.5
                val row = floor(COMBINED / 2 - y + 0.5).toInt() - 1
                val col = floor(COMBINED / 2 + x + 0.5).toInt() - 1
                if (row < 0 || col < 0 || row >= COMBINED - 1 || col >= COMBINED - 1) continue
                val mean = (mm(row, col) + mm(row, col + 1) + mm(row + 1, col) + mm(row + 1, col + 1)) / 4
                // The values are mm in 10 minutes; store what the regular radar would show for that rain.
                if (mean > 0) out[r * SIZE + c] = code(bend((mean * 6).toFloat(), REAL, SEEN))
            }
        }
        return out
    }

    /**
     * Drop rain that came from nowhere: patches mostly far from any rain in the combined picture 10 minutes earlier.
     * This removes the long spokes that interference draws. Without the earlier picture, do not show the later one.
     */
    fun clean(now: ByteArray, before: ByteArray): ByteArray {
        val near = BooleanArray(SIZE * SIZE)
        val run = IntArray(SIZE + 1)
        for (y in 0 until SIZE) {
            for (x in 0 until SIZE) run[x + 1] = run[x] + if (before[y * SIZE + x] != 0.toByte()) 1 else 0
            if (run[SIZE] == 0) continue
            for (to in max(0, y - REACH_CLEAN)..min(SIZE - 1, y + REACH_CLEAN)) {
                val w = sqrt((REACH_CLEAN * REACH_CLEAN - (to - y) * (to - y)).toDouble()).toInt()
                for (x in 0 until SIZE) if (run[min(SIZE, x + w + 1)] > run[max(0, x - w)]) near[to * SIZE + x] = true
            }
        }
        val out = now.copyOf()
        val todo = BooleanArray(now.size) { now[it] != 0.toByte() }
        val patch = IntArray(now.size)
        for (start in now.indices) {
            if (!todo[start]) continue
            todo[start] = false
            patch[0] = start
            var size = 1
            var at = 0
            var close = 0
            while (at < size) {
                val c = patch[at++]
                if (near[c]) close++
                for (i in max(0, c / SIZE - 1)..min(SIZE - 1, c / SIZE + 1))
                    for (j in max(0, c % SIZE - 1)..min(SIZE - 1, c % SIZE + 1))
                        if (todo[i * SIZE + j]) { todo[i * SIZE + j] = false; patch[size++] = i * SIZE + j }
            }
            if (close * 2 < size) for (k in 0 until size) out[patch[k]] = 0
        }
        return out
    }

    private fun code(mm: Float): Byte =
        if (mm < WET) 0 else min(round(40 * log10(max(mm / 0.1, 1.0))) + 1, 254.0).toInt().toByte()

    private val VALUE = FloatArray(256) { if (it == 0) 0f else (0.1 * 10.0.pow((it - 1) / 40.0)).toFloat() }

    // ---- Intensity

    private val SEEN = doubleArrayOf(0.1, 0.2, 0.35, 0.7, 1.0, 2.4, 4.5, 30.0).also { a -> for (i in a.indices) a[i] = ln(a[i]) }
    private val REAL = doubleArrayOf(0.1, 0.45, 1.1, 3.3, 5.5, 13.5, 30.0, 150.0).also { a -> for (i in a.indices) a[i] = ln(a[i]) }

    private fun correct(mm: Float) = bend(mm, SEEN, REAL)

    /** Straight lines between the points of a table, in logarithms. Below the table nothing changes. */
    private fun bend(mm: Float, from: DoubleArray, to: DoubleArray): Float {
        if (mm < WET) return mm
        val x = ln(mm.toDouble()).coerceIn(from.first(), from.last())
        var i = 0
        while (i < from.size - 2 && x >= from[i + 1]) i++
        return exp(to[i] + (x - from[i]) / (from[i + 1] - from[i]) * (to[i + 1] - to[i])).toFloat()
    }

    // ---- Motion

    /** Logarithm of the rain, blurred, so that light and heavy rain both count. */
    private fun echo(mm: FloatArray): DoubleArray {
        val k = DoubleArray(13) { exp(-(it - 6.0) * (it - 6.0) / 8.0) }
        val total = k.sum()
        for (i in k.indices) k[i] /= total
        var a = DoubleArray(SIZE * SIZE) { if (mm[it] == 0f) 0.0 else log10(1 + mm[it] / 0.1) }
        repeat(2) {
            // Blur down the columns and transpose, twice.
            val out = DoubleArray(a.size)
            for (y in 0 until SIZE) for (x in 0 until SIZE) {
                val v = a[y * SIZE + x]
                if (v != 0.0) for (i in max(0, y - 6)..min(SIZE - 1, y + 6)) out[x * SIZE + i] += v * k[y - i + 6]
            }
            a = out
        }
        return a
    }

    /** Sums over blocks of [BLOCK] cells to sums over tiles of 2 x 2 blocks. */
    private fun addTiles(blocks: DoubleArray, to: DoubleArray, at: Int) {
        val n = SIDE + 1
        for (r in 0 until SIDE) for (c in 0 until SIDE)
            to[at + r * SIDE + c] += blocks[r * n + c] + blocks[r * n + c + 1] + blocks[(r + 1) * n + c] + blocks[(r + 1) * n + c + 1]
    }

    /** Best shift of a score surface, finer than one cell, and its score. */
    private fun peak(score: DoubleArray): DoubleArray {
        var top = 0
        for (i in score.indices) if (score[i] > score[top]) top = i
        val i = top / SHIFTS
        val j = top % SHIFTS
        fun fine(before: Double, at: Double, after: Double): Double {
            val bend = before - 2 * at + after
            return if (bend < 0) 0.5 * (before - after) / bend else 0.0
        }
        val dy = if (i in 1 until SHIFTS - 1) fine(score[top - SHIFTS], score[top], score[top + SHIFTS]) else 0.0
        val dx = if (j in 1 until SHIFTS - 1) fine(score[top - 1], score[top], score[top + 1]) else 0.0
        return doubleArrayOf(i - REACH + dy, j - REACH + dx, score[top])
    }

    /** Down and right motion of every cell in cells per step, or null when there is nothing to compare. */
    private fun flow(all: List<FloatArray?>, stop: () -> Boolean): Array<DoubleArray>? {
        val slots = all.takeLast(BACK + 1)
        val have = slots.indices.filter { slots[it] != null }
        if (have.size < 2) return null
        val n = SIDE + 1
        val tiles = SIDE * SIDE
        val both = DoubleArray(SHIFTS * SHIFTS * tiles)
        val second = DoubleArray(SHIFTS * SHIFTS * tiles)
        val first = DoubleArray(tiles)
        val echoes = have.associateWith { echo(slots[it]!!) }
        for ((i, j) in have.zipWithNext()) {
            val a = echoes.getValue(i)
            val b = echoes.getValue(j)
            val lag = j - i
            // Only the wet part of every row takes part in the products.
            val left = IntArray(SIZE) { y -> (0 until SIZE).firstOrNull { a[y * SIZE + it] != 0.0 } ?: SIZE }
            val right = IntArray(SIZE) { y -> (SIZE - 1 downTo 0).firstOrNull { a[y * SIZE + it] != 0.0 } ?: -1 }
            val area = DoubleArray((SIZE + 1) * (SIZE + 1))
            for (y in 0 until SIZE) {
                var run = 0.0
                for (x in 0 until SIZE) {
                    run += b[y * SIZE + x] * b[y * SIZE + x]
                    area[(y + 1) * (SIZE + 1) + x + 1] = area[y * (SIZE + 1) + x + 1] + run
                }
            }
            val blocks = DoubleArray(n * n)
            for (c in a.indices) blocks[c / SIZE / BLOCK * n + c % SIZE / BLOCK] += a[c] * a[c]
            addTiles(blocks, first, 0)
            for (sy in 0 until SHIFTS) {
                if (stop()) return null
                val dy = (sy - REACH) * lag
                for (sx in 0 until SHIFTS) {
                    val dx = (sx - REACH) * lag
                    val at = (sy * SHIFTS + sx) * tiles
                    blocks.fill(0.0)
                    for (y in max(0, -dy) until min(SIZE, SIZE - dy)) {
                        var x = max(left[y], -dx)
                        val end = min(right[y], SIZE - 1 - dx)
                        val shift = dy * SIZE + dx
                        while (x <= end) {
                            val last = min(end, x / BLOCK * BLOCK + BLOCK - 1)
                            val block = y / BLOCK * n + x / BLOCK
                            var sum = 0.0
                            for (c in y * SIZE + x..y * SIZE + last) sum += a[c] * b[c + shift]
                            blocks[block] += sum
                            x = last + 1
                        }
                    }
                    addTiles(blocks, both, at)
                    for (r in 0 until SIDE) for (c in 0 until SIDE) {
                        val y0 = (r * BLOCK + dy).coerceIn(0, SIZE) * (SIZE + 1)
                        val y1 = ((r + 2) * BLOCK + dy).coerceIn(0, SIZE) * (SIZE + 1)
                        val x0 = (c * BLOCK + dx).coerceIn(0, SIZE)
                        val x1 = ((c + 2) * BLOCK + dx).coerceIn(0, SIZE)
                        second[at + r * SIDE + c] += area[y1 + x1] - area[y0 + x1] - area[y1 + x0] + area[y0 + x0]
                    }
                }
            }
        }
        val v = Array(2) { DoubleArray(SIZE * SIZE) }
        val total = first.sum()
        if (total <= 0 || second.sum() <= 0) return v
        val whole = peak(DoubleArray(SHIFTS * SHIFTS) { s ->
            var p = 0.0
            var q = 0.0
            for (t in s * tiles until (s + 1) * tiles) { p += both[t]; q += second[t] }
            p / sqrt(total * q + 1e-9)
        })
        val near = Array(SIDE) { c -> DoubleArray(SIZE) { exp(-(it - c * BLOCK - BLOCK + 0.5).pow(2) / (2 * SPREAD * SPREAD)) } }
        val weight = DoubleArray(SIZE * SIZE) { 1.0 }
        for (i in 0..1) v[i].fill(whole[i])
        for (r in 0 until SIDE) {
            // Sum over the tiles of one row first, then spread the sums down.
            val sums = Array(3) { DoubleArray(SIZE) }
            for (c in 0 until SIDE) {
                val t = r * SIDE + c
                if (first[t] < 1) continue
                val p = peak(DoubleArray(SHIFTS * SHIFTS) { both[it * tiles + t] / sqrt(first[t] * max(second[it * tiles + t], 0.0) + 1e-9) })
                // A tile that disagrees wildly with the whole picture is noise or a fixed echo.
                if (hypot(p[0] - whole[0], p[1] - whole[1]) > 4) continue
                val w = sqrt(first[t]) * max(p[2], 0.0).pow(4)
                for (x in 0 until SIZE) {
                    val here = w * near[c][x]
                    sums[0][x] += here * p[0]
                    sums[1][x] += here * p[1]
                    sums[2][x] += here
                }
            }
            for (y in 0 until SIZE) for (x in 0 until SIZE) {
                val c = y * SIZE + x
                v[0][c] += near[r][y] * sums[0][x]
                v[1][c] += near[r][y] * sums[1][x]
                weight[c] += near[r][y] * sums[2][x]
            }
        }
        for (c in weight.indices) { v[0][c] /= weight[c]; v[1][c] /= weight[c] }
        return v
    }

    /** Bilinear weights at a point; [get] returns 0 outside the grid. */
    private inline fun sample(y: Double, x: Double, get: (Int) -> Double): Double {
        if (y <= -1 || x <= -1 || y >= SIZE || x >= SIZE) return 0.0
        val i = floor(y).toInt()
        val j = floor(x).toInt()
        val v = y - i
        val u = x - j
        var sum = 0.0
        for (k in 0..3) {
            val r = i + (k shr 1)
            val c = j + (k and 1)
            if (r < 0 || c < 0 || r >= SIZE || c >= SIZE) continue
            sum += get(r * SIZE + c) * (if (k > 1) v else 1 - v) * (if (k and 1 == 1) u else 1 - u)
        }
        return sum
    }

    // ---- Forecast

    /** 0..1 around each cell: the share of rain among the [known] cells in a circle that grows with the step. */
    private fun chance(field: FloatArray, known: BooleanArray, step: Int): FloatArray {
        val r = 1.5 + 0.5 * step
        val reach = r.toInt()
        val run = IntArray(SIZE * (SIZE + 1))
        val runKnown = IntArray(run.size)
        for (y in 0 until SIZE) for (x in 0 until SIZE) {
            run[y * (SIZE + 1) + x + 1] = run[y * (SIZE + 1) + x] + if (field[y * SIZE + x] >= WET) 1 else 0
            runKnown[y * (SIZE + 1) + x + 1] = runKnown[y * (SIZE + 1) + x] + if (known[y * SIZE + x]) 1 else 0
        }
        val total = IntArray(SIZE * SIZE)
        val cells = IntArray(SIZE * SIZE)
        for (dy in -reach..reach) {
            val w = sqrt(r * r - dy * dy).toInt()
            for (y in max(0, -dy) until min(SIZE, SIZE - dy)) {
                val from = (y + dy) * (SIZE + 1)
                for (x in 0 until SIZE) {
                    val a = from + max(x - w, 0)
                    val b = from + min(x + w + 1, SIZE)
                    total[y * SIZE + x] += run[b] - run[a]
                    cells[y * SIZE + x] += runKnown[b] - runKnown[a]
                }
            }
        }
        return FloatArray(total.size) { (total[it].toDouble() / max(cells[it], 1)).toFloat() }
    }

    private val SQUARE = intArrayOf(0, 1, SIZE, SIZE + 1)

    /** Average of the known cells of every 2 x 2. */
    private fun half(a: FloatArray, known: BooleanArray) = FloatArray(HALF * HALF) {
        val c = it / HALF * 2 * SIZE + it % HALF * 2
        var sum = 0f
        var n = 0
        for (d in SQUARE) if (known[c + d]) { sum += a[c + d]; n++ }
        if (n == 0) 0f else sum / n
    }

    /** Cells the radar never sees. They must be shown as unknown, not as dry. */
    private val away: BooleanArray by lazy {
        fun mercator(lat: Double) = asinh(tan(Math.toRadians(lat)))
        val row = (mercator(NORTH) - mercator(32.007)) / (mercator(NORTH) - mercator(SOUTH)) * SIZE - 0.5
        val col = (34.814 - WEST) / (EAST - WEST) * SIZE - 0.5
        val kmX = cos(Math.toRadians(32.007)) * 111.32 * (EAST - WEST) / SIZE
        val kmY = kmX * (mercator(NORTH) - mercator(SOUTH)) / Math.toRadians(EAST - WEST)
        BooleanArray(SIZE * SIZE) { hypot((it / SIZE - row) * kmY, (it % SIZE - col) * kmX) > 280 }
    }

    /**
     * The next hour, from [PAST] decoded pictures 5 minutes apart, oldest first, null where one is missing.
     * The last one must be there. A place whose rain comes from where the radar does not see is [NO_DATA] from that
     * step on, not dry. With one picture only, there is a measurement and no forecast.
     * Returns null if [stop] became true. Needs up to about 50 MB while it runs.
     */
    fun forecast(slots: List<ByteArray?>, stop: () -> Boolean = { false }): Result? {
        require(slots.size == PAST && slots.last() != null) { "need $PAST slots, the last one with a picture" }
        require(slots.all { it == null || it.size == SIZE * SIZE }) { "a picture has the wrong size" }
        val grid = ByteArray(2 * (STEPS + 1) * HALF * HALF) { NO_DATA.toByte() }
        val map = ByteArray((PAST + STEPS) * SIZE * SIZE) { NO_DATA.toByte() }
        val fixed = ByteArray(256) { code(correct(VALUE[it])) }
        for ((k, slot) in slots.withIndex()) if (slot != null)
            for (c in slot.indices) if (!away[c]) map[k * SIZE * SIZE + c] = fixed[slot[c].toInt() and 255]

        fun write(step: Int, p: FloatArray, mm: FloatArray, known: BooleanArray) {
            val at = step * HALF * HALF
            for (c in p.indices) {
                val big = c / HALF * 2 * SIZE + c % HALF * 2
                var n = 0
                for (d in SQUARE) if (known[big + d]) n++
                if (n < 2) continue
                grid[at + c] = round(100.0 * p[c]).toInt().toByte()
                // Where rain is likely but the moved picture is dry, use the light rain around it.
                val rain = if (p[c] >= 0.4f && mm[c] < WET) WET else mm[c]
                grid[(STEPS + 1) * HALF * HALF + at + c] = code(correct(rain))
            }
        }

        val back = slots.takeLast(BACK + 1).map { s -> s?.let { FloatArray(it.size) { c -> VALUE[it[c].toInt() and 255] } } }
        val now = back.last()!!
        val known = BooleanArray(now.size) { !away[it] }
        write(0, half(FloatArray(now.size) { if (now[it] >= WET) 1f else 0f }, known), half(now, known), known)
        val v = flow(back, stop)
        if (stop()) return null
        if (v == null) return Result(grid, map)
        val ys = DoubleArray(now.size) { (it / SIZE).toDouble() }
        val xs = DoubleArray(now.size) { (it % SIZE).toDouble() }
        val moved = FloatArray(now.size)
        for (step in 0 until STEPS) {
            if (stop()) return null
            // Every cell looks back to where its rain comes from.
            for (c in moved.indices) {
                val y = ys[c].coerceIn(0.0, SIZE - 1.0)
                val x = xs[c].coerceIn(0.0, SIZE - 1.0)
                ys[c] -= sample(y, x) { v[0][it] }
                xs[c] -= sample(y, x) { v[1][it] }
                val i = floor(ys[c] + 0.5).toInt()
                val j = floor(xs[c] + 0.5).toInt()
                if (known[c] && (i < 0 || j < 0 || i >= SIZE || j >= SIZE || away[i * SIZE + j])) known[c] = false
                moved[c] = if (known[c]) sample(ys[c], xs[c]) { now[it].toDouble() }.toFloat() else 0f
                if (known[c]) map[(PAST + step) * SIZE * SIZE + c] = code(correct(moved[c]))
            }
            write(step + 1, half(chance(moved, known, step), known), half(moved, known), known)
        }
        return Result(grid, map)
    }
}
