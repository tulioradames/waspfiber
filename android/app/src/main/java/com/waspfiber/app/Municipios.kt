package com.waspfiber.app

import android.content.Context
import org.json.JSONObject
import org.osmdroid.util.BoundingBox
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

/** leva o mapa ate a area [sul, oeste, norte, leste] (espera o mapa ter tamanho) */
fun irParaArea(mapa: MapView, area: DoubleArray, animar: Boolean = false) {
    val caixa = BoundingBox(area[2], area[3], area[0], area[1])
    if (mapa.width > 0 && mapa.height > 0) mapa.zoomToBoundingBox(caixa, animar, 40)
    else mapa.addOnFirstLayoutListener { _, _, _, _, _ -> mapa.zoomToBoundingBox(caixa, false, 40) }
}
