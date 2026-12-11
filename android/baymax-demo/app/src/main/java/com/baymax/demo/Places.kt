package com.baymax.demo

import android.Manifest
import android.annotation.SuppressLint
import android.content.ContentValues
import android.content.Context
import android.content.pm.PackageManager
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.location.Location
import android.location.LocationManager
import android.os.Build
import android.os.CancellationSignal
import androidx.core.content.ContextCompat
import androidx.core.location.LocationManagerCompat
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.util.concurrent.Executors
import kotlin.coroutines.resume
import kotlin.math.round

/**
 * 주변 음식점 찾기: 휴대폰 위치(대략) + 카카오 로컬 API 키워드 검색.
 * docs/decisions/2026-12-08-location-for-nearby-restaurants.md, docs/specs/personalized_menu_recommendation_spec.md F5·F6
 *
 * - 위치는 ACCESS_COARSE_LOCATION만 쓴다. 밖으로 보낼 때 소수 셋째 자리(약 100m)로 반올림한다.
 * - 카카오에 보내는 것: 음식 이름 검색어, 반올림 좌표, 반경, REST 키. 건강 기록·프로필·섭취량은 보내지 않는다.
 * - 검색 결과는 (검색어, 반올림 좌표, 반경) 키로 기기 SQLite에 24시간 캐시한다.
 */
data class Coord(val lat: Double, val lng: Double) {
    /** 외부로 보낼 좌표(약 100m 단위). */
    fun rounded() = Coord(round(lat * 1000) / 1000, round(lng * 1000) / 1000)
}

object LocationProvider {
    fun hasPermission(context: Context) =
        ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED

    /**
     * 지금 위치 한 번. 최근 10분 안의 마지막 위치가 있으면 바로 쓴다. 없으면 제공자를 차례로 묻되 전체 timeoutMs 안에서만.
     * 그래도 없으면 최근 30분 안의 마지막 위치, 그것도 없으면 null.
     * 2026-12-08: 제공자마다 8초씩 기다려 에뮬레이터에서 메뉴 추천 첫 단계가 11초 넘게 시작되지 않았다.
     */
    @SuppressLint("MissingPermission")
    suspend fun current(context: Context, timeoutMs: Long = 6000): Coord? {
        if (!hasPermission(context)) return null
        val lm = context.getSystemService(LocationManager::class.java) ?: return null
        val providers = buildList {
            if (Build.VERSION.SDK_INT >= 31) add(LocationManager.FUSED_PROVIDER)
            add(LocationManager.NETWORK_PROVIDER)
            add(LocationManager.GPS_PROVIDER)
        }.filter { runCatching { lm.isProviderEnabled(it) }.getOrDefault(false) }
        fun last(maxAgeMs: Long) = providers.mapNotNull { runCatching { lm.getLastKnownLocation(it) }.getOrNull() }
            .filter { System.currentTimeMillis() - it.time < maxAgeMs }.maxByOrNull { it.time }
        last(10 * 60_000)?.let { return Coord(it.latitude, it.longitude) }
        val deadline = System.currentTimeMillis() + timeoutMs
        for (p in providers) {
            val left = deadline - System.currentTimeMillis()
            if (left <= 0) break
            val loc = withTimeoutOrNull(left) {
                suspendCancellableCoroutine<Location?> { cont ->
                    val cancel = CancellationSignal()
                    cont.invokeOnCancellation { cancel.cancel() }
                    LocationManagerCompat.getCurrentLocation(lm, p, cancel, Executors.newSingleThreadExecutor()) { cont.resume(it) }
                }
            }
            if (loc != null) return Coord(loc.latitude, loc.longitude)
        }
        return last(30 * 60_000)?.let { Coord(it.latitude, it.longitude) }
    }
}

class PlaceSearch(context: Context, private val restKey: String = BuildConfig.KAKAO_REST_KEY) {

    /** categoryPath: 카카오 분류 전체("음식점 > 한식 > 죽"). matched: 이름이나 분류에 검색어가 들어 있다. */
    data class Place(val id: String, val name: String, val category: String, val distanceM: Int?, val address: String,
                     val phone: String, val url: String, val categoryPath: String = "", val matched: Boolean = false)

    data class Result(val query: String, val places: List<Place>, val fromCache: Boolean, val error: String? = null)

    val configured get() = restKey.isNotBlank()

    private val db = Cache(context.applicationContext)

    fun search(query: String, at: Coord, radiusM: Int, size: Int): Result {
        val c = at.rounded()
        val key = "$query|${c.lat}|${c.lng}|$radiusM"
        db.get(key)?.let { return Result(query, rank(query, it).take(size), fromCache = true) }
        return try {
            val places = fetch(query, c, radiusM, size)
            db.put(key, places)
            Result(query, rank(query, places), fromCache = false)
        } catch (e: Exception) {
            Result(query, emptyList(), fromCache = false, error = e.message ?: e.javaClass.simpleName)
        }
    }

    private fun fetch(query: String, c: Coord, radiusM: Int, size: Int): List<Place> {
        val q = URLEncoder.encode(query, "UTF-8")
        val url = URL("$BASE?query=$q&x=${c.lng}&y=${c.lat}&radius=$radiusM&category_group_code=FD6&sort=distance&size=$size")
        val conn = (url.openConnection() as HttpURLConnection).apply {
            connectTimeout = 8000; readTimeout = 10000; requestMethod = "GET"
            setRequestProperty("Authorization", "KakaoAK $restKey")
        }
        try {
            val code = conn.responseCode
            val body = (if (code in 200..299) conn.inputStream else conn.errorStream)?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (code !in 200..299) {
                // 키 값은 오류 문구에 넣지 않는다
                val msg = runCatching { JSONObject(body).optString("message") }.getOrNull().orEmpty()
                error("카카오 HTTP $code ${msg.take(80)}")
            }
            val docs = JSONObject(body).optJSONArray("documents") ?: return emptyList()
            return (0 until docs.length()).map { i ->
                val d = docs.getJSONObject(i)
                val path = d.optString("category_name")
                Place(d.optString("id"), d.optString("place_name"), path.substringAfterLast(" > "),
                    d.optString("distance").toIntOrNull(), d.optString("road_address_name").ifBlank { d.optString("address_name") },
                    d.optString("phone"), d.optString("place_url"), categoryPath = path)
            }
        } finally {
            conn.disconnect()
        }
    }

    // v2: categoryPath를 저장한다(정렬에 쓴다). 이전 캐시는 지운다
    private class Cache(ctx: Context) : SQLiteOpenHelper(ctx, "place_search.db", null, 2) {
        override fun onCreate(db: SQLiteDatabase) {
            db.execSQL("CREATE TABLE place_cache (k TEXT PRIMARY KEY, rows TEXT NOT NULL, fetched_at INTEGER NOT NULL)")
        }
        override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
            db.execSQL("DROP TABLE IF EXISTS place_cache"); onCreate(db)
        }

        fun get(k: String): List<Place>? = readableDatabase.rawQuery(
            "SELECT rows FROM place_cache WHERE k = ? AND fetched_at > ?", arrayOf(k, (System.currentTimeMillis() - TTL_MS).toString()),
        ).use { c ->
            if (!c.moveToFirst()) return null
            val arr = JSONArray(c.getString(0))
            (0 until arr.length()).map { i ->
                arr.getJSONObject(i).let { o ->
                    Place(o.optString("id"), o.optString("name"), o.optString("category"),
                        if (o.isNull("distance")) null else o.optInt("distance"), o.optString("address"), o.optString("phone"), o.optString("url"),
                        categoryPath = o.optString("path"))
                }
            }
        }

        fun put(k: String, rows: List<Place>) {
            val arr = JSONArray(rows.map {
                JSONObject().put("id", it.id).put("name", it.name).put("category", it.category).put("distance", it.distanceM ?: JSONObject.NULL)
                    .put("address", it.address).put("phone", it.phone).put("url", it.url).put("path", it.categoryPath)
            })
            writableDatabase.insertWithOnConflict("place_cache", null, ContentValues().apply {
                put("k", k); put("rows", arr.toString()); put("fetched_at", System.currentTimeMillis())
            }, SQLiteDatabase.CONFLICT_REPLACE)
        }
    }

    companion object {
        /**
         * 이름이나 카카오 분류에 검색어가 든 매장을 앞에, 그 안에서는 가까운 순.
         * 카카오 키워드 검색은 장소 정보 전체로 맞춰서 '죽'에 뷔페·칼국수집이 섞인다(2026-12-08 에뮬레이터).
         */
        fun rank(query: String, places: List<Place>): List<Place> {
            val q = query.replace(" ", "")
            return places.map { p ->
                p.copy(matched = q.isNotEmpty() && (p.name.replace(" ", "").contains(q) || p.categoryPath.replace(" ", "").contains(q)))
            }.sortedWith(compareBy<Place>({ !it.matched }, { it.distanceM ?: Int.MAX_VALUE }))
        }

        const val BASE = "https://dapi.kakao.com/v2/local/search/keyword.json"
        const val SOURCE_NAME = "카카오맵"
        private const val TTL_MS = 24L * 3600 * 1000
    }
}
