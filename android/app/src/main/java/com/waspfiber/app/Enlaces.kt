package com.waspfiber.app

import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.asin
import kotlin.math.cos
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Cabos entre locais (igual ao waspfiber.py B0.48): o cabo de um diagrama
 * continua no cabo de outro diagrama da cidade. Cada um guarda, no seu
 * equipamento, o "enlace":
 *   {"diagrama", "cabo", "titulo", "saida", "saida_outro", "rota": [[lat, lon]...], "metros"}
 * "saida" = a ponta (A/B) deste cabo que vai pro outro local.
 */
object Enlaces {
    const val PERDA_CABO_DB_KM = 0.35
    const val MAX_DIAGRAMAS = 40

    fun perda(metros: Double) = maxOf(0.0, metros) * PERDA_CABO_DB_KM / 1000.0

    /** metros ao longo dos pontos (haversine) */
    fun distancia(pontos: List<Pair<Double, Double>>): Double {
        var total = 0.0
        for (i in 1 until pontos.size) {
            val (la1, lo1) = pontos[i - 1]; val (la2, lo2) = pontos[i]
            val f1 = Math.toRadians(la1); val f2 = Math.toRadians(la2)
            val df = f2 - f1; val dl = Math.toRadians(lo2 - lo1)
            val a = sin(df / 2) * sin(df / 2) + cos(f1) * cos(f2) * sin(dl / 2) * sin(dl / 2)
            total += 2 * 6371000.0 * asin(min(1.0, sqrt(a)))
        }
        return total
    }

    fun enlace(conteudo: JSONObject, cabo: String): JSONObject? {
        val eqs = conteudo.optJSONArray("equipamentos") ?: return null
        for (i in 0 until eqs.length()) {
            val e = eqs.getJSONObject(i)
            if (e.optString("id") == cabo) return e.optJSONObject("enlace")?.takeIf { it.optString("diagrama").isNotEmpty() }
        }
        return null
    }

    fun definir(conteudo: JSONObject, cabo: String, enlace: JSONObject?) {
        val eqs = conteudo.optJSONArray("equipamentos") ?: return
        for (i in 0 until eqs.length()) {
            val e = eqs.getJSONObject(i)
            if (e.optString("id") == cabo) { if (enlace == null) e.remove("enlace") else e.put("enlace", enlace); return }
        }
    }

    fun fibrasPorTubo(conteudo: JSONObject, cabo: String): Int {
        val eqs = conteudo.optJSONArray("equipamentos") ?: return 12
        for (i in 0 until eqs.length()) if (eqs.getJSONObject(i).optString("id") == cabo)
            return eqs.getJSONObject(i).optInt("fibras_por_tubo", 12)
        return 12
    }

    /** as pontas de cabo que seguem pra outro local: (ponta -> titulo do local) */
    fun pontasDeSaida(m: Modelo): Map<Ponta, String> {
        val r = HashMap<Ponta, String>()
        for (e in m.equipamentos()) if (e.tipo == Modelo.CABO) {
            val enl = enlace(m.json, e.id) ?: continue
            val lado = enl.optString("saida").takeIf { it == "A" || it == "B" } ?: "B"
            val titulo = enl.optString("titulo").ifEmpty { enl.optString("diagrama") }
            e.modulos.firstOrNull { it.id == lado }?.portas?.forEach { r[it.ponta] = titulo }
        }
        return r
    }

    /** diagramas citados pelos cabos deste conteudo */
    fun ligados(conteudo: JSONObject): List<String> {
        val eqs = conteudo.optJSONArray("equipamentos") ?: return emptyList()
        return (0 until eqs.length()).mapNotNull { eqs.getJSONObject(it).optJSONObject("enlace")?.optString("diagrama") }
            .filter { it.isNotEmpty() }.distinct()
    }

    fun rota(enlace: JSONObject): List<Pair<Double, Double>> {
        val r = enlace.optJSONArray("rota") ?: return emptyList()
        return (0 until r.length()).mapNotNull { i ->
            r.optJSONArray(i)?.let { if (it.length() >= 2) it.getDouble(0) to it.getDouble(1) else null }
        }
    }

    fun rotaJson(pontos: List<Pair<Double, Double>>) =
        JSONArray().also { a -> pontos.forEach { (la, lo) -> a.put(JSONArray().put(la).put(lo)) } }

    /** a ponta que fica livre neste diagrama (a que sai pro outro local) */
    fun pontaDeSaida(m: Modelo, cabo: String, preferida: String): String {
        val fusA = m.fusoes().count { (it.a.eq == cabo && it.a.modulo == "A") || (it.b.eq == cabo && it.b.modulo == "A") }
        val fusB = m.fusoes().count { (it.a.eq == cabo && it.a.modulo == "B") || (it.b.eq == cabo && it.b.modulo == "B") }
        return when {
            fusA == 0 && fusB > 0 -> "A"
            fusB == 0 && fusA > 0 -> "B"
            else -> preferida
        }
    }

    /**
     * Junta o diagrama aberto com os ligados (ja carregados em [outros]) numa
     * rede so, pro sinal e o rastreio atravessarem os locais. Os equipamentos
     * do aberto ficam com o id de sempre; os dos outros viram "<diagrama>::<id>"
     * com o nome "<local> · <nome>". Mesma regra do PC (montar_rede_composta).
     */
    fun composta(atual: JSONObject, didAtual: String, outros: Map<String, JSONObject>): Modelo {
        val conteudos = LinkedHashMap<String, JSONObject>()
        conteudos[didAtual] = atual
        val fila = ArrayDeque(listOf(didAtual))
        while (fila.isNotEmpty() && conteudos.size < MAX_DIAGRAMAS) {
            val did = fila.removeFirst()
            for (o in ligados(conteudos[did]!!)) if (o !in conteudos && conteudos.size < MAX_DIAGRAMAS) {
                outros[o]?.let { conteudos[o] = it; fila.addLast(o) }
            }
        }
        fun novoId(did: String, id: String) = if (did == didAtual) id else "$did::$id"
        val eqs = JSONArray(); val fus = JSONArray()
        val titulos = HashMap<String, String>()
        for ((did, c) in conteudos) {
            val titulo = c.optJSONObject("local")?.optString("nome")?.ifEmpty { null } ?: did
            titulos[did] = titulo
            val ce = c.optJSONArray("equipamentos") ?: JSONArray()
            for (i in 0 until ce.length()) {
                val e = JSONObject(ce.getJSONObject(i).toString())
                e.put("id", novoId(did, e.getString("id")))
                if (did != didAtual) e.put("nome", "$titulo · ${e.optString("nome")}")
                eqs.put(e)
            }
            // normaliza as fusoes antigas (sem lado) no proprio diagrama antes de prefixar
            val sub = Modelo(JSONObject(c.toString()))
            for (f in sub.fusoes()) {
                fus.put(JSONObject().put("id", if (did == didAtual) f.id else "$did::${f.id}").put("rotulo", f.rotulo)
                    .put("eq_a", novoId(did, f.a.eq)).put("modulo_a", f.a.modulo).put("porta_a", f.a.porta)
                    .put("eq_b", novoId(did, f.b.eq)).put("modulo_b", f.b.modulo).put("porta_b", f.b.porta))
            }
        }
        val ids = (0 until eqs.length()).associate { eqs.getJSONObject(it).getString("id") to eqs.getJSONObject(it) }
        val feitos = HashSet<String>()
        for ((did, c) in conteudos) {
            val ce = c.optJSONArray("equipamentos") ?: continue
            for (i in 0 until ce.length()) {
                val e = ce.getJSONObject(i)
                val enl = e.optJSONObject("enlace") ?: continue
                val od = enl.optString("diagrama")
                if (od !in conteudos) continue
                val a = novoId(did, e.getString("id")); val b = novoId(od, enl.optString("cabo"))
                val ea = ids[a] ?: continue; val eb = ids[b] ?: continue
                if (a == b) continue
                val chave = listOf(a, b).sorted().joinToString("|")
                if (!feitos.add(chave)) continue
                val sa = enl.optString("saida").takeIf { it == "A" || it == "B" } ?: "B"
                val sb = enl.optString("saida_outro").takeIf { it == "A" || it == "B" } ?: "A"
                val metros = enl.optDouble("metros", 0.0).let { if (it.isNaN()) 0.0 else it }
                val n = minOf(ea.optInt("num_portas"), eb.optInt("num_portas"))
                for (k in 1..n) fus.put(JSONObject().put("id", "ENL::$a::$b::$k")
                    .put("rotulo", "cabo ate ${titulos[od] ?: ""} (${"%.0f".format(java.util.Locale.US, metros)} m)")
                    .put("eq_a", a).put("modulo_a", sa).put("porta_a", k)
                    .put("eq_b", b).put("modulo_b", sb).put("porta_b", k)
                    .put("perda", perda(metros)))
            }
        }
        val j = JSONObject().put("versao", atual.optString("versao")).put("local", atual.optJSONObject("local") ?: JSONObject())
            .put("equipamentos", eqs).put("fusoes", fus)
        return Modelo(j)
    }
}
