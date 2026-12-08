package com.baymax.demo

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/**
 * 메뉴 추천의 외부 검색: 식약처 식품안전나라 Open API "조리식품의 레시피 DB"(COOKRCP01).
 * docs/decisions/2026-12-08-menu-recommendation-search.md, 2026-12-07-scope-today-features-and-external-food-search.md 결정 6
 *
 * - 보내는 것은 메뉴 이름 검색어와 인증키뿐이다. 섭취량·시각·프로필·기기 정보는 붙이지 않는다(헤더도 기본값 그대로).
 * - 결과는 기기 SQLite에 7일 캐시한다(속도와 호출 한도). 캐시에는 이름·분류·영양성분만 남기고 사진·조리법은 버린다.
 * - 인증키가 없으면 공개 시험 키 "sample"로 동작한다(BuildConfig.FOOD_API_KEY).
 */
class FoodSearch(context: Context, private val apiKey: String = BuildConfig.FOOD_API_KEY) {

    data class Recipe(val id: String, val name: String, val category: String, val kcal: Double?, val carbohydrateG: Double?,
                      val proteinG: Double?, val fatG: Double?, val sodiumMg: Double?) {
        fun toJson(query: String): JSONObject = JSONObject().put("query", query).put("id", id).put("name", name)
            .put("category", category).put("kcal", kcal ?: JSONObject.NULL).put("carbohydrate_g", carbohydrateG ?: JSONObject.NULL)
            .put("protein_g", proteinG ?: JSONObject.NULL).put("fat_g", fatG ?: JSONObject.NULL).put("sodium_mg", sodiumMg ?: JSONObject.NULL)
    }

    data class Result(val query: String, val recipes: List<Recipe>, val fromCache: Boolean, val millis: Long, val error: String? = null)

    private val db = Cache(context.applicationContext)

    /** 이름(RCP_NM) 부분 일치 검색. 실패해도 예외를 던지지 않고 error에 이유를 담는다(다른 검색어는 계속한다). */
    fun search(query: String): Result {
        val t0 = System.currentTimeMillis()
        db.get(query)?.let { return Result(query, it, fromCache = true, millis = System.currentTimeMillis() - t0) }
        return try {
            val rows = fetch(query)
            db.put(query, rows)
            Result(query, rows, fromCache = false, millis = System.currentTimeMillis() - t0)
        } catch (e: Exception) {
            Result(query, emptyList(), fromCache = false, millis = System.currentTimeMillis() - t0, error = e.message ?: e.javaClass.simpleName)
        }
    }

    private fun fetch(query: String): List<Recipe> {
        val q = URLEncoder.encode(query, "UTF-8").replace("+", "%20")
        val url = URL("$BASE/$apiKey/$SERVICE/json/1/$MAX_ROWS/RCP_NM=$q")
        val conn = (url.openConnection() as HttpURLConnection).apply {
            connectTimeout = 8000; readTimeout = 12000; requestMethod = "GET"
        }
        try {
            if (conn.responseCode != 200) error("HTTP ${conn.responseCode}")
            val body = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            val root = JSONObject(body).getJSONObject(SERVICE)
            val code = root.optJSONObject("RESULT")?.optString("CODE").orEmpty()
            if (code == "INFO-200") return emptyList()   // 해당하는 데이터 없음
            if (code.isNotEmpty() && code != "INFO-000") error("$code ${root.optJSONObject("RESULT")?.optString("MSG")}")
            val arr = root.optJSONArray("row") ?: return emptyList()
            return (0 until arr.length()).map { i ->
                val r = arr.getJSONObject(i)
                Recipe(r.optString("RCP_SEQ"), r.optString("RCP_NM").trim(), r.optString("RCP_PAT2").trim(),
                    num(r, "INFO_ENG"), num(r, "INFO_CAR"), num(r, "INFO_PRO"), num(r, "INFO_FAT"), num(r, "INFO_NA"))
            }
        } finally {
            conn.disconnect()
        }
    }

    private fun num(o: JSONObject, k: String): Double? = o.optString(k).trim().toDoubleOrNull()?.takeIf { it.isFinite() && it >= 0 }

    private class Cache(ctx: Context) : SQLiteOpenHelper(ctx, "food_search.db", null, 1) {
        override fun onCreate(db: SQLiteDatabase) {
            db.execSQL("CREATE TABLE search_cache (query TEXT PRIMARY KEY, rows TEXT NOT NULL, fetched_at INTEGER NOT NULL)")
        }
        override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
            db.execSQL("DROP TABLE IF EXISTS search_cache"); onCreate(db)
        }

        fun get(query: String): List<Recipe>? = readableDatabase.rawQuery(
            "SELECT rows FROM search_cache WHERE query = ? AND fetched_at > ?",
            arrayOf(query, (System.currentTimeMillis() - TTL_MS).toString()),
        ).use { c ->
            if (!c.moveToFirst()) return null
            val arr = JSONArray(c.getString(0))
            (0 until arr.length()).map { i ->
                arr.getJSONObject(i).let { o ->
                    fun d(k: String) = if (o.isNull(k)) null else o.optDouble(k)
                    Recipe(o.optString("id"), o.optString("name"), o.optString("category"), d("kcal"), d("carbohydrate_g"),
                        d("protein_g"), d("fat_g"), d("sodium_mg"))
                }
            }
        }

        fun put(query: String, rows: List<Recipe>) {
            writableDatabase.insertWithOnConflict("search_cache", null, ContentValues().apply {
                put("query", query)
                put("rows", JSONArray(rows.map { it.toJson(query) }).toString())
                put("fetched_at", System.currentTimeMillis())
            }, SQLiteDatabase.CONFLICT_REPLACE)
        }
    }

    companion object {
        const val BASE = "http://openapi.foodsafetykorea.go.kr/api"
        const val SERVICE = "COOKRCP01"
        const val SITE = "foodsafetykorea.go.kr"
        const val MAX_ROWS = 20
        private const val TTL_MS = 7L * 24 * 3600 * 1000
    }
}
