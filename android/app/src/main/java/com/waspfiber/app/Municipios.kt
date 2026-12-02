package com.waspfiber.app

import android.content.Context
import org.json.JSONObject
import org.osmdroid.views.MapView

/** um municipio da lista: area = [sul, oeste, norte, leste] */
data class Municipio(val nome: String, val area: DoubleArray)

/**
 * Lista de municipios (M0.11), guardada dentro do app (assets/municipios.json,
 * gerada por android/mapa/municipios_app.py a partir dos limites do
 * OpenStreetMap): criar cidade escolhendo estado -> cidade e levar o mapa ate
 * ela, mesmo sem internet.
 */
object Municipios {
    private var porUf: Map<String, List<Municipio>>? = null

    private fun carregar(ctx: Context): Map<String, List<Municipio>> = porUf ?: run {
        val j = try {
            JSONObject(ctx.assets.open("municipios.json").bufferedReader(Charsets.UTF_8).use { it.readText() })
        } catch (e: Exception) { JSONObject() }
        j.keys().asSequence().associateWith { uf ->
            val a = j.getJSONArray(uf)
            (0 until a.length()).map { i ->
                val m = a.getJSONArray(i)
                Municipio(m.getString(0), DoubleArray(4) { k -> m.getDouble(k + 1) })
            }
        }.also { porUf = it }
    }

    /** estados que tem a lista de cidades */
    fun ufs(ctx: Context): List<String> = carregar(ctx).keys.sorted()

    fun daUf(ctx: Context, uf: String): List<Municipio> = carregar(ctx)[uf.uppercase()].orEmpty()

    fun achar(ctx: Context, nome: String, uf: String): Municipio? {
        val k = chave(nome)
        return daUf(ctx, uf).firstOrNull { chave(it.nome) == k }
    }

    fun chave(t: String) = java.text.Normalizer.normalize(t.trim().lowercase(), java.text.Normalizer.Form.NFD)
        .replace(Regex("\\p{Mn}+"), "")
}

/** o ponto esta dentro da area [sul, oeste, norte, leste]? */
fun dentroDaArea(area: DoubleArray, lat: Double, lon: Double) =
    lat in area[0]..area[2] && lon in area[1]..area[3]

/**
 * Leva o mapa ate a area [sul, oeste, norte, leste] (M0.12: conta o zoom aqui
 * mesmo, sem o zoomToBoundingBox do osmdroid, que antes do mapa ter tamanho
 * deixava o mapa la longe, no zoom minimo). Sem tamanho ainda, usa o da tela
 * e acerta de novo quando o mapa aparecer.
 */
fun irParaArea(mapa: MapView, area: DoubleArray) {
    fun aplicar(w: Int, h: Int) {
        val (sul, oeste, norte, leste) = area.toList()
        val tile = org.osmdroid.util.TileSystem.getTileSize().toDouble()
        fun y(lat: Double) = Math.log(Math.tan(Math.PI / 4 + Math.toRadians(lat) / 2))
        val dLon = (leste - oeste).coerceAtLeast(0.005)
        val dY = (y(norte) - y(sul)).coerceAtLeast(0.0001)
        val zx = Math.log(w * 0.85 * 360.0 / (tile * dLon)) / Math.log(2.0)
        val zy = Math.log(h * 0.85 * 2 * Math.PI / (tile * dY)) / Math.log(2.0)
        val z = minOf(zx, zy).coerceIn(3.0, 17.0)
        mapa.controller.setZoom(z)
        mapa.controller.setCenter(org.osmdroid.util.GeoPoint((sul + norte) / 2, (oeste + leste) / 2))
    }
    if (mapa.width > 0 && mapa.height > 0) aplicar(mapa.width, mapa.height)
    else {
        val dm = mapa.context.resources.displayMetrics
        aplicar(dm.widthPixels, (dm.heightPixels * 0.75).toInt())
        mapa.addOnFirstLayoutListener { _, _, _, _, _ -> aplicar(mapa.width, mapa.height) }
    }
}
