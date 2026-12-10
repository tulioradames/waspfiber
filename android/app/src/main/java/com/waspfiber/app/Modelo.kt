package com.waspfiber.app

import org.json.JSONArray
import org.json.JSONObject

/**
 * O diagrama de fusao, editado direto no MESMO JSON do programa de PC
 * (waspfiber.py: Rede / Equipamento / Modulo / Fusao). Tudo o que o app nao
 * conhece (posicao no desenho, potencia, conectores...) fica como esta.
 * As regras sao as mesmas do PC:
 *  - DIO: cada porta tem traseira (T, fusao) e frente (F, cordao);
 *  - cabo: cada fibra tem ponta A e ponta B, sempre 1 fusao por ponta;
 *  - porta simplex aceita 1 fusao, duplex 2;
 *  - splitter: porta 1 = ENT, as outras S1, S2...; OLT conta a partir de 0;
 *  - nao liga uma porta nela mesma.
 */

data class Ponta(val eq: String, val modulo: String, val porta: Int)

/** "1 fusão", "3 fusões" (M0.15: nada de "fusao(oes)") */
fun quantos(n: Int, singular: String, plural: String = singular + "s") = "$n ${if (n == 1) singular else plural}"

data class InfoPorta(val ponta: Ponta, val rotulo: String, val corFibra: Int?, val nomeCor: String?)

data class InfoModulo(val id: String, val nome: String, val tipo: String, val portas: List<InfoPorta>)

data class InfoEquipamento(val id: String, val nome: String, val tipo: String,
                           val modulos: List<InfoModulo>) {
    val totalPortas get() = modulos.sumOf { it.portas.size }
}

data class InfoFusao(val id: String, val a: Ponta, val b: Ponta, val rotulo: String)

class ErroModelo(mensagem: String) : Exception(mensagem)

class Modelo(val json: JSONObject) {

    companion object {
        const val DIO = "DIO"
        const val CABO = "CABO"
        const val ACOMODADOR = "ACOMODADOR"
        val ATIVOS = listOf("OLT", "SWITCH", "RB")
        val TODOS = listOf(CABO, DIO, ACOMODADOR) + ATIVOS
        /** o que entra em cada local (igual ao PC): CEO e CTO so cabo e acomodador */
        val TIPOS_POR_LOCAL = mapOf("CEO" to listOf(CABO, ACOMODADOR), "CTO" to listOf(CABO, ACOMODADOR))
        val LADOS = mapOf(DIO to listOf("T" to "Traseira (fusão)", "F" to "Frente (conector)"),
                          CABO to listOf("A" to "Ponta A", "B" to "Ponta B"))
        val LADO_PADRAO = mapOf(DIO to "F", CABO to "A")
        /** 1x2 desbalanceados (os mesmos nomes do PC): "1x2 10/90" -> (% da S1, % da S2).
         *  S1 = derivacao (o menor percentual), S2 = passagem (o maior) */
        val PERCENTUAIS_SPLITTER: Map<String, Pair<Int, Int>> =
            listOf(1, 5, 10, 15, 20, 25, 30, 35, 40, 45).associate { "1x2 $it/${100 - it}" to (it to 100 - it) }
        /** "- CTO" = splitter de atendimento da CTO (o mesmo nome no PC); os
         *  desbalanceados vem depois dos balanceados, pra ficar no fim das listas */
        val SPLITTERS = linkedMapOf("1x2" to 2, "1x4" to 4, "1x8" to 8, "1x16" to 16,
                                    "1x32" to 32, "1x64" to 64,
                                    "1x8 - CTO" to 8, "1x16 - CTO" to 16)
            .apply { for (t in PERCENTUAIS_SPLITTER.keys) put(t, 2) }
        val PLACAS_OLT = linkedMapOf("GPON-8" to 8, "GPON-16" to 16, "CONTROLE" to 4)
        val GRUPAMENTOS = linkedMapOf("SFP" to "Portas SFP+/SFP28", "QSFP" to "Portas QSFP (40/100GE)")
        const val MAX_SPLITTERS = 12

        /** codigo de cores ABNT NBR 14721 (o mesmo do PC) */
        val CORES_ABNT = listOf(
            "verde" to 0xFF2E9E44.toInt(), "amarelo" to 0xFFF2D200.toInt(),
            "branco" to 0xFFF0F0F0.toInt(), "azul" to 0xFF2F6FDE.toInt(),
            "vermelho" to 0xFFE03030.toInt(), "violeta" to 0xFF8A3FD1.toInt(),
            "marrom" to 0xFF8B5A2B.toInt(), "rosa" to 0xFFFF5FA8.toInt(),
            "preto" to 0xFF0B0B0B.toInt(), "cinza" to 0xFF8F8F8F.toInt(),
            "laranja" to 0xFFFF8A1F.toInt(), "aqua" to 0xFF33D6E6.toInt())

        fun corFibra(numero: Int, fibrasPorTubo: Int): Pair<String, Int> {
            val fpt = fibrasPorTubo.coerceAtLeast(1)
            return CORES_ABNT[((numero - 1) % fpt) % 12]
        }

        fun nomeTipo(tipo: String) = when (tipo) {
            ACOMODADOR -> "Acomodador"; CABO -> "Cabo"; else -> tipo
        }
    }

    init {
        if (!json.has("equipamentos")) json.put("equipamentos", JSONArray())
        if (!json.has("fusoes")) json.put("fusoes", JSONArray())
        normalizarFusoes()
    }

    private val eqs get() = json.getJSONArray("equipamentos")
    private val fus get() = json.getJSONArray("fusoes")

    private fun eqJson(id: String): JSONObject? {
        for (i in 0 until eqs.length()) if (eqs.getJSONObject(i).getString("id") == id) return eqs.getJSONObject(i)
        return null
    }

    private fun temLados(tipo: String) = tipo == DIO || tipo == CABO

    /** fusao antiga com porta de DIO/cabo sem lado = frente do DIO / ponta A */
    private fun normalizarFusoes() {
        for (i in 0 until fus.length()) {
            val f = fus.getJSONObject(i)
            for (lado in listOf("a", "b")) {
                if (f.isNull("modulo_$lado") || !f.has("modulo_$lado")) {
                    val eq = eqJson(f.getString("eq_$lado"))
                    val tipo = eq?.optString("tipo") ?: ""
                    LADO_PADRAO[tipo]?.let { f.put("modulo_$lado", it) }
                }
            }
        }
    }

    // ---------------- leitura ----------------
    fun equipamentos(): List<InfoEquipamento> = (0 until eqs.length())
        .map { eqs.getJSONObject(it) }
        .sortedBy { it.optInt("ordem") }
        .map { info(it) }

    fun equipamento(id: String): InfoEquipamento? = eqJson(id)?.let { info(it) }

    private fun info(e: JSONObject): InfoEquipamento {
        val id = e.getString("id")
        val tipo = e.getString("tipo")
        val modulos = mutableListOf<InfoModulo>()
        if (temLados(tipo)) {
            val n = e.optInt("num_portas")
            val fpt = e.optInt("fibras_por_tubo", 12)
            for ((lado, nome) in LADOS[tipo]!!) {
                modulos += InfoModulo(lado, nome, "LADO", (1..n).map { p ->
                    if (tipo == CABO) {
                        val (cor, rgb) = corFibra(p, fpt)
                        InfoPorta(Ponta(id, lado, p), "Fibra $p", rgb, cor)
                    } else InfoPorta(Ponta(id, lado, p), "Porta $p", null, null)
                })
            }
        } else {
            val ms = e.optJSONArray("modulos") ?: JSONArray()
            for (i in 0 until ms.length()) {
                val m = ms.getJSONObject(i)
                val mid = m.getString("id")
                val mtipo = m.optString("tipo")
                val numeros = m.optJSONObject("portas")?.keys()?.asSequence()?.map { it.toInt() }?.sorted()?.toList().orEmpty()
                modulos += InfoModulo(mid, m.optString("nome"), mtipo, numeros.map { p ->
                    InfoPorta(Ponta(id, mid, p), rotuloPorta(tipo, mtipo, p), null, null)
                })
            }
        }
        return InfoEquipamento(id, e.optString("nome"), tipo, modulos)
    }

    fun rotuloPorta(tipoEq: String, tipoModulo: String, porta: Int): String = when {
        tipoModulo in SPLITTERS -> {
            val pct = PERCENTUAIS_SPLITTER[tipoModulo]
            when {
                porta == 1 -> "ENT"
                pct != null && porta == 2 -> "S1 ${pct.first}%"     // desbalanceado: derivacao
                pct != null && porta == 3 -> "S2 ${pct.second}%"    // passagem
                else -> "S${porta - 1}"
            }
        }
        tipoEq == "OLT" -> "PON ${porta - 1}"
        else -> "Porta $porta"
    }

    /** "DIO-01 porta 5 (traseira)" / "C1 fibra 5 (azul) ponta A" / "CTO / Splitter 1 S3" */
    fun nomePonta(p: Ponta): String {
        val e = eqJson(p.eq) ?: return "${p.eq}:${p.porta}"
        val nome = e.optString("nome")
        return when (e.optString("tipo")) {
            DIO -> "$nome porta ${p.porta} (${if (p.modulo == "T") "traseira" else "frente"})"
            CABO -> "$nome fibra ${p.porta} (${corFibra(p.porta, e.optInt("fibras_por_tubo", 12)).first}) ponta ${p.modulo}"
            else -> {
                val m = modulo(e, p.modulo)
                "$nome / ${m?.optString("nome") ?: p.modulo} ${rotuloPorta(e.optString("tipo"), m?.optString("tipo") ?: "", p.porta)}"
            }
        }
    }

    /** cor ABNT da fibra, se a ponta e de um cabo */
    fun corDaFibra(p: Ponta): Int? {
        val e = eqJson(p.eq) ?: return null
        if (e.optString("tipo") != CABO) return null
        return corFibra(p.porta, e.optInt("fibras_por_tubo", 12)).second
    }

    /** "C1 Rua das Flores · F1 verde (B)" - cabe numa linha na lista de portas */
    fun nomeCurto(p: Ponta): String {
        val e = eqJson(p.eq) ?: return nomePonta(p)
        val nome = e.optString("nome")
        return when (e.optString("tipo")) {
            CABO -> "$nome · F${p.porta} ${corFibra(p.porta, e.optInt("fibras_por_tubo", 12)).first} (${p.modulo})"
            DIO -> "$nome · P${p.porta} ${if (p.modulo == "T") "traseira" else "frente"}"
            else -> nomePonta(p)
        }
    }

    private fun modulo(e: JSONObject, id: String): JSONObject? {
        val ms = e.optJSONArray("modulos") ?: return null
        for (i in 0 until ms.length()) if (ms.getJSONObject(i).getString("id") == id) return ms.getJSONObject(i)
        return null
    }

    fun fusoes(): List<InfoFusao> = (0 until fus.length()).map { i ->
        val f = fus.getJSONObject(i)
        InfoFusao(f.getString("id"),
                  Ponta(f.getString("eq_a"), f.optString("modulo_a"), f.getInt("porta_a")),
                  Ponta(f.getString("eq_b"), f.optString("modulo_b"), f.getInt("porta_b")),
                  f.optString("rotulo"))
    }

    fun fusoesNa(p: Ponta): List<InfoFusao> = fusoes().filter { it.a == p || it.b == p }

    fun outraPonta(f: InfoFusao, p: Ponta) = if (f.a == p) f.b else f.a

    /** quantas fusoes a porta aceita (simplex 1, duplex 2; cabo sempre 1) */
    fun limite(p: Ponta): Int {
        val e = eqJson(p.eq) ?: return 0
        val tipo = e.optString("tipo")
        if (tipo == CABO) return 1
        if (tipo == DIO) {
            val esp = e.optJSONObject("portas_especiais")?.optJSONObject(p.modulo)?.optJSONObject(p.porta.toString())
            return if (esp?.optString("tipo_gbic") == "DUPLEX") 2 else 1
        }
        val porta = modulo(e, p.modulo)?.optJSONObject("portas")?.optJSONObject(p.porta.toString()) ?: return 0
        return if (porta.optString("tipo_gbic", "SIMPLEX") == "DUPLEX") 2 else 1
    }

    fun livre(p: Ponta) = fusoesNa(p).size < limite(p)

    fun ocupacao(eq: InfoEquipamento): Pair<Int, Int> {
        val usadas = fusoes().flatMap { listOf(it.a, it.b) }.filter { it.eq == eq.id }.toSet()
        return if (eq.tipo == DIO || eq.tipo == CABO) {
            val n = eq.modulos.firstOrNull()?.portas?.size ?: 0
            (1..n).count { num -> usadas.any { it.porta == num } } to n
        } else usadas.size to eq.totalPortas
    }

    private fun existe(p: Ponta): Boolean {
        val e = eqJson(p.eq) ?: return false
        return if (temLados(e.optString("tipo")))
            LADOS[e.optString("tipo")]!!.any { it.first == p.modulo } && p.porta in 1..e.optInt("num_portas")
        else modulo(e, p.modulo)?.optJSONObject("portas")?.has(p.porta.toString()) == true
    }

    // ---------------- fusoes ----------------
    fun criarFusao(a: Ponta, b: Ponta, rotulo: String = ""): InfoFusao {
        if (!existe(a)) throw ErroModelo("A porta ${nomePonta(a)} não existe.")
        if (!existe(b)) throw ErroModelo("A porta ${nomePonta(b)} não existe.")
        if (a == b) throw ErroModelo("Não é possível ligar uma porta a ela mesma.")
        for (p in listOf(a, b)) {
            if (fusoesNa(p).size >= limite(p))
                throw ErroModelo("A porta ${nomePonta(p)} já está ocupada.")
        }
        val n = json.optInt("_contador_fusao", fus.length()) + 1
        json.put("_contador_fusao", n)
        var id = "FUS-%04d".format(n)
        val ids = fusoes().map { it.id }.toSet()
        var extra = n
        while (id in ids) { extra++; id = "FUS-%04d".format(extra); json.put("_contador_fusao", extra) }
        fus.put(JSONObject().put("id", id).put("rotulo", rotulo)
                    .put("eq_a", a.eq).put("modulo_a", a.modulo).put("porta_a", a.porta)
                    .put("eq_b", b.eq).put("modulo_b", b.modulo).put("porta_b", b.porta))
        return InfoFusao(id, a, b, rotulo)
    }

    /** fusao em sequencia: a..a+n-1 com b..b+n-1 (igual ao Shift do PC). Se
     *  faltar porta ou alguma estiver ocupada, nao cria nenhuma. */
    fun criarEmSequencia(a: Ponta, b: Ponta, quantidade: Int, rotulo: String = ""): Int {
        val pares = (0 until quantidade).map {
            Ponta(a.eq, a.modulo, a.porta + it) to Ponta(b.eq, b.modulo, b.porta + it)
        }
        for ((pa, pb) in pares) {
            if (!existe(pa)) throw ErroModelo("Não há ${quantidade} portas a partir de ${nomePonta(a)}.")
            if (!existe(pb)) throw ErroModelo("Não há ${quantidade} portas a partir de ${nomePonta(b)}.")
            if (!livre(pa)) throw ErroModelo("${nomePonta(pa)} já está ocupada.")
            if (!livre(pb)) throw ErroModelo("${nomePonta(pb)} já está ocupada.")
        }
        pares.forEachIndexed { i, (pa, pb) ->
            criarFusao(pa, pb, if ("#" in rotulo) rotulo.replace("#", (i + 1).toString()) else rotulo)
        }
        return pares.size
    }

    fun removerFusao(id: String) {
        for (i in 0 until fus.length()) if (fus.getJSONObject(i).getString("id") == id) { fus.remove(i); return }
    }

    fun definirRotulo(id: String, rotulo: String) {
        for (i in 0 until fus.length()) if (fus.getJSONObject(i).getString("id") == id) {
            fus.getJSONObject(i).put("rotulo", rotulo); return
        }
    }

    // ---------------- equipamentos ----------------
    fun tipoLocal(): String = json.optJSONObject("local")?.optString("tipo").orEmpty()

    fun tiposPermitidos(): List<String> = TIPOS_POR_LOCAL[tipoLocal()] ?: TODOS

    private fun faixaX(tipo: String) = when (tipo) {
        ACOMODADOR -> 0.0; CABO -> 440.0; DIO -> 800.0; else -> 1660.0
    }

    /** altura aproximada da caixa no desenho do PC (so pra nao empilhar uma
     *  em cima da outra; no PC, "Organizar" arruma de vez) */
    private fun alturaAprox(e: JSONObject): Double {
        val tipo = e.optString("tipo")
        if (temLados(tipo)) return 70.0 + e.optInt("num_portas") * 26.0
        val ms = e.optJSONArray("modulos") ?: JSONArray()
        var portas = 0
        for (i in 0 until ms.length()) portas += ms.getJSONObject(i).optJSONObject("portas")?.length() ?: 0
        return 90.0 + ms.length() * 30.0 + portas * 22.0
    }

    fun adicionarEquipamento(tipo: String, nome: String, quantidade: Int = 0,
                             fibrasPorTubo: Int = 12, tipoSplitter: String = "1x8"): InfoEquipamento {
        if (tipo !in TODOS) throw ErroModelo("Tipo inválido.")
        if (tipo !in tiposPermitidos()) throw ErroModelo(
            "Em ${tipoLocal()} só entram: ${tiposPermitidos().joinToString(", ") { nomeTipo(it) }}.")
        if (nome.isBlank()) throw ErroModelo("Informe o nome.")
        if (temLados(tipo) && quantidade < 1)
            throw ErroModelo("Informe pelo menos 1 ${if (tipo == CABO) "fibra" else "porta"}.")
        val ids = (0 until eqs.length()).map { eqs.getJSONObject(it).getString("id") }.toSet()
        var cont = json.optInt("_contador", eqs.length())
        var id: String
        do { cont++; id = "%s-%03d".format(tipo, cont) } while (id in ids)
        json.put("_contador", cont)
        val ordem = json.optInt("_contador_ordem", eqs.length()) + 1
        json.put("_contador_ordem", ordem)
        val fx = faixaX(tipo)
        var y = 0.0
        for (i in 0 until eqs.length()) {
            val e = eqs.getJSONObject(i)
            if (faixaX(e.optString("tipo")) == fx)
                y = maxOf(y, e.optDouble("pos_y", 0.0) + alturaAprox(e) + 40.0)
        }
        val e = JSONObject().put("id", id).put("nome", nome.trim()).put("tipo", tipo)
            .put("ordem", ordem).put("lado", JSONObject.NULL).put("pos_x", fx).put("pos_y", y)
            .put("orientacao", if (tipo == DIO || tipo == "OLT") "vertical" else "horizontal")
        if (temLados(tipo)) {
            e.put("num_portas", quantidade)
            if (tipo == CABO) e.put("fibras_por_tubo", fibrasPorTubo.coerceIn(1, 24))
        } else {
            e.put("modulos", JSONArray()).put("_contador_modulo", 0)
        }
        eqs.put(e)
        if (tipo == ACOMODADOR) repeat(quantidade.coerceIn(0, MAX_SPLITTERS)) { adicionarSplitter(id, tipoSplitter) }
        return info(e)
    }

    // ---------------- imagens (M0.35, o mesmo campo do PC B0.86) ----------------
    fun imagens(eqId: String): List<InfoImagem> {
        val arr = eqJson(eqId)?.optJSONArray("imagens") ?: return emptyList()
        return (0 until arr.length()).mapNotNull { i ->
            val o = arr.optJSONObject(i) ?: return@mapNotNull null
            val id = o.optString("id")
            if (id.isEmpty()) null
            else InfoImagem(id, o.optString("mini"), o.optString("nome"), o.optString("quando"), o.optString("por"))
        }
    }

    fun anexarImagem(eqId: String, img: InfoImagem, posicao: Int = -1) {
        val eq = eqJson(eqId) ?: throw ErroModelo("Equipamento não encontrado.")
        if (imagens(eqId).any { it.id == img.id }) return
        val lista = imagens(eqId).toMutableList()
        lista.add(if (posicao in 0..lista.size) posicao else lista.size, img)
        eq.put("imagens", JSONArray(lista.map {
            JSONObject().put("id", it.id).put("mini", it.mini).put("nome", it.nome)
                .put("quando", it.quando).put("por", it.por)
        }))
    }

    /** devolve a posicao que ela ocupava (pro Desfazer), ou -1 */
    fun removerImagem(eqId: String, id: String): Int {
        val eq = eqJson(eqId) ?: return -1
        val arr = eq.optJSONArray("imagens") ?: return -1
        for (i in 0 until arr.length()) if (arr.optJSONObject(i)?.optString("id") == id) {
            arr.remove(i)
            if (arr.length() == 0) eq.remove("imagens")
            return i
        }
        return -1
    }

    fun renomearEquipamento(id: String, nome: String) {
        if (nome.isBlank()) throw ErroModelo("Informe o nome.")
        eqJson(id)?.put("nome", nome.trim())
    }

    fun removerEquipamento(id: String) {
        for (i in fus.length() - 1 downTo 0) {
            val f = fus.getJSONObject(i)
            if (f.getString("eq_a") == id || f.getString("eq_b") == id) fus.remove(i)
        }
        for (i in 0 until eqs.length()) if (eqs.getJSONObject(i).getString("id") == id) { eqs.remove(i); return }
    }

    private fun novoModulo(eqId: String, prefixo: String, nome: String, tipo: String, portas: Int,
                           gbicFixo: String?, conector: String?, polimento: String?): InfoModulo {
        val e = eqJson(eqId) ?: throw ErroModelo("Equipamento não encontrado.")
        val ms = e.optJSONArray("modulos") ?: JSONArray().also { e.put("modulos", it) }
        val cont = e.optInt("_contador_modulo", ms.length()) + 1
        e.put("_contador_modulo", cont)
        val id = "%s-%s-%02d".format(eqId, prefixo, cont)
        val ps = JSONObject()
        for (n in 1..portas) {
            ps.put(n.toString(), JSONObject().put("numero", n).put("tipo_gbic", gbicFixo ?: "SIMPLEX")
                .put("conector", conector ?: JSONObject.NULL).put("polimento", polimento ?: JSONObject.NULL))
        }
        ms.put(JSONObject().put("id", id).put("nome", nome).put("tipo", tipo)
                   .put("gbic_fixo", gbicFixo ?: JSONObject.NULL).put("portas", ps))
        return info(e).modulos.first { it.id == id }
    }

    fun adicionarSplitter(eqId: String, tipo: String): InfoModulo {
        val e = eqJson(eqId) ?: throw ErroModelo("Equipamento não encontrado.")
        if (e.optString("tipo") != ACOMODADOR) throw ErroModelo("Splitter só em acomodador.")
        val n = e.optJSONArray("modulos")?.length() ?: 0
        if (n >= MAX_SPLITTERS) throw ErroModelo("No máximo $MAX_SPLITTERS splitters.")
        val saidas = SPLITTERS[tipo] ?: throw ErroModelo("Splitter inválido.")
        return novoModulo(eqId, "SPLIT", "Splitter ${n + 1} ($tipo)", tipo, 1 + saidas, "SIMPLEX", "SC", "APC")
    }

    fun adicionarPlaca(eqId: String, tipo: String): InfoModulo {
        val e = eqJson(eqId) ?: throw ErroModelo("Equipamento não encontrado.")
        if (e.optString("tipo") != "OLT") throw ErroModelo("Placa só em OLT.")
        val portas = PLACAS_OLT[tipo] ?: throw ErroModelo("Placa inválida.")
        val n = e.optJSONArray("modulos")?.length() ?: 0
        val rotulo = when (tipo) {
            "CONTROLE" -> "Placa de Controle (4 portas)"; else -> "Placa GPON ($portas portas)"
        }
        return if (tipo == "CONTROLE") novoModulo(eqId, "PLACA", "Placa ${n + 1} ($rotulo)", tipo, portas, null, "LC", "UPC")
        else novoModulo(eqId, "PLACA", "Placa ${n + 1} ($rotulo)", tipo, portas, "SIMPLEX", "SC", "UPC")
    }

    fun adicionarGrupamento(eqId: String, tipo: String, portas: Int): InfoModulo {
        val e = eqJson(eqId) ?: throw ErroModelo("Equipamento não encontrado.")
        if (e.optString("tipo") !in listOf("SWITCH", "RB")) throw ErroModelo("Grupamento só em switch ou RB.")
        if (portas < 1) throw ErroModelo("Pelo menos 1 porta.")
        val nome = "${GRUPAMENTOS[tipo] ?: throw ErroModelo("Grupamento invalido.")} (${portas}p)"
        return novoModulo(eqId, "GRP", nome, tipo, portas, null, "LC", "UPC")
    }

    fun removerModulo(eqId: String, moduloId: String) {
        val e = eqJson(eqId) ?: return
        for (i in fus.length() - 1 downTo 0) {
            val f = fus.getJSONObject(i)
            if ((f.getString("eq_a") == eqId && f.optString("modulo_a") == moduloId) ||
                (f.getString("eq_b") == eqId && f.optString("modulo_b") == moduloId)) fus.remove(i)
        }
        val ms = e.optJSONArray("modulos") ?: return
        for (i in 0 until ms.length()) if (ms.getJSONObject(i).getString("id") == moduloId) { ms.remove(i); return }
    }

    fun copia(): Modelo = Modelo(JSONObject(json.toString()))

    // ---------------- sinal (potencia) - o mesmo calculo do PC ----------------
    private fun portaJson(p: Ponta): JSONObject? =
        eqJson(p.eq)?.let { modulo(it, p.modulo) }?.optJSONObject("portas")?.optJSONObject(p.porta.toString())

    fun ehAtivo(eqId: String) = eqJson(eqId)?.optString("tipo") in ATIVOS

    /** potencia de saida (dBm) informada numa porta de OLT / switch / RB */
    fun potencia(p: Ponta): Double? {
        if (!ehAtivo(p.eq)) return null
        val pj = portaJson(p) ?: return null
        return if (pj.has("potencia") && !pj.isNull("potencia")) pj.getDouble("potencia") else null
    }

    fun definirPotencia(p: Ponta, dbm: Double?) {
        if (!ehAtivo(p.eq)) throw ErroModelo("Só porta de OLT, switch ou RB tem potência de saída.")
        if (dbm != null && dbm !in -40.0..30.0) throw ErroModelo("Potência fora da faixa: use de -40 a +30 dBm.")
        val pj = portaJson(p) ?: throw ErroModelo("Porta não encontrada.")
        if (dbm == null) pj.remove("potencia") else pj.put("potencia", dbm)
    }

    fun definirPotenciaNoModulo(eqId: String, moduloId: String, dbm: Double?) {
        val e = equipamento(eqId) ?: return
        e.modulos.firstOrNull { it.id == moduloId }?.portas?.forEach { definirPotencia(it.ponta, dbm) }
    }

    class NoSinal(val ponta: Ponta, val nome: String, val via: String, val rotulo: String,
                  val perda: Double, val perdaAcum: Double, val potencia: Double?,
                  val fusaoId: String?, val soFusao: String?) {
        val filhos = mutableListOf<NoSinal>()
        var truncado = false
    }

    /** enlaces entre locais (rede composta) levam a perda do cabo no campo "perda" */
    private val perdaDaFusao: Map<String, Double>
        get() = (0 until fus.length()).map { fus.getJSONObject(it) }
            .filter { it.has("perda") && !it.isNull("perda") }
            .associate { it.getString("id") to it.getDouble("perda") }

    private class Salto(val destino: Ponta, val via: String, val perda: Double, val rotulo: String,
                        val fusaoId: String?, val soFusao: String? = null)

    /** por onde o sinal segue a partir de uma porta (waspfiber.py: _saltos_da_porta) */
    private fun saltos(p: Ponta, viaEntrada: String?, chegouPor: String?, soFusao: String?): List<Salto> {
        val r = mutableListOf<Salto>()
        for (f in fusoesNa(p)) {
            if (soFusao != null && f.id != soFusao) continue
            if (viaEntrada == "fusao") continue   // numa porta duplex, TX e RX sao caminhos diferentes
            r += Salto(outraPonta(f, p), "fusao", perdaDaFusao[f.id] ?: PERDA_FUSAO_DB, f.rotulo, f.id)
        }
        val e = eqJson(p.eq) ?: return r
        val tipo = e.optString("tipo")
        if (temLados(tipo)) {
            for ((outro, _) in LADOS[tipo]!!) {
                if (outro == p.modulo) continue
                if (tipo == DIO) {
                    var par: String? = null
                    if (limite(p) == 2 && chegouPor != null) {
                        val daqui = fusoesNa(p).map { it.id }.sorted()
                        val deLa = fusoesNa(Ponta(p.eq, outro, p.porta)).map { it.id }.sorted()
                        val k = daqui.indexOf(chegouPor)
                        if (k >= 0) par = if (k < deLa.size) deLa[k] else "-"
                    }
                    r += Salto(Ponta(p.eq, outro, p.porta), "dio", PERDA_CONECTOR_DB, "conector", null, par)
                } else {
                    r += Salto(Ponta(p.eq, outro, p.porta), "cabo", 0.0,
                               "fibra ${p.porta} ${corFibra(p.porta, e.optInt("fibras_por_tubo", 12)).first}", null)
                }
            }
        } else {
            val m = modulo(e, p.modulo)
            val mtipo = m?.optString("tipo") ?: ""
            if (mtipo in SPLITTERS) {
                // a perda e a da SAIDA por onde o sinal passa (no desbalanceado a S1 perde mais)
                if (p.porta == 1) {
                    if (viaEntrada != "splitter") {
                        val nums = m!!.optJSONObject("portas")?.keys()?.asSequence()?.map { it.toInt() }?.sorted()?.toList().orEmpty()
                        for (n in nums) if (n != 1)
                            r += Salto(Ponta(p.eq, p.modulo, n), "splitter", perdaSplitter(mtipo, n), mtipo, null)
                    }
                } else r += Salto(Ponta(p.eq, p.modulo, 1), "splitter", perdaSplitter(mtipo, p.porta), mtipo, null)
            }
        }
        return r
    }

    /** a arvore do caminho do sinal a partir de uma porta (waspfiber.py: rastrear_caminho) */
    fun rastrear(origem: Ponta, potenciaDbm: Double?): NoSinal {
        var nos = 1
        fun novo(p: Ponta, via: String, rotulo: String, perda: Double, acum: Double, fid: String?, so: String?) =
            NoSinal(p, nomePonta(p), via, rotulo, perda, acum, potenciaDbm?.let { it - acum }, fid, so)
        val raiz = novo(origem, "inicio", "", 0.0, 0.0, null, null)
        fun expandir(no: NoSinal, visitados: Set<Ponta>, prof: Int) {
            if (prof >= MAX_PROFUNDIDADE || nos >= MAX_NOS) { no.truncado = true; return }
            for (s in saltos(no.ponta, no.via, no.fusaoId, no.soFusao)) {
                if (s.destino in visitados) continue
                if (nos >= MAX_NOS) { no.truncado = true; return }
                nos++
                val filho = novo(s.destino, s.via, s.rotulo, s.perda, no.perdaAcum + s.perda, s.fusaoId, s.soFusao)
                no.filhos += filho
                expandir(filho, visitados + s.destino, prof + 1)
            }
        }
        expandir(raiz, setOf(origem), 0)
        return raiz
    }

    class Potencias(val portas: Map<Ponta, Double>, val fusoes: Map<String, Double>, val fontes: Map<Ponta, Double>)

    /** de cada porta de OLT/ativo com potencia, quanto chega em cada porta e fibra
     *  (se dois caminhos chegam no mesmo ponto, vale o mais forte) */
    fun calcularPotencias(): Potencias {
        val portas = HashMap<Ponta, Double>(); val fusoes = HashMap<String, Double>(); val fontes = HashMap<Ponta, Double>()
        for (e in equipamentos()) {
            if (e.tipo !in ATIVOS) continue
            for (m in e.modulos) for (p in m.portas) {
                val dbm = potencia(p.ponta) ?: continue
                fontes[p.ponta] = dbm
                val pilha = ArrayDeque(listOf(rastrear(p.ponta, dbm)))
                while (pilha.isNotEmpty()) {
                    val no = pilha.removeLast()
                    no.potencia?.let { v ->
                        if (v > (portas[no.ponta] ?: -999.0)) portas[no.ponta] = v
                        no.fusaoId?.let { if (v > (fusoes[it] ?: -999.0)) fusoes[it] = v }
                    }
                    pilha.addAll(no.filhos)
                }
            }
        }
        return Potencias(portas, fusoes, fontes)
    }
}

const val PERDA_FUSAO_DB = 0.1
const val PERDA_CONECTOR_DB = 0.5
// os mesmos valores tipicos do programa de PC (B1.2)
val PERDA_SPLITTER_DB = mapOf("1x2" to 3.7, "1x4" to 7.3, "1x8" to 10.5, "1x16" to 13.7,
                              "1x32" to 17.1, "1x64" to 20.5,
                              "1x8 - CTO" to 10.5, "1x16 - CTO" to 13.7)
/** splitter desbalanceado 1x2: perda (dB) da S1 (derivacao) e da S2 (passagem), iguais ao PC */
val PERDA_SPLITTER_DESBAL_DB = mapOf("1x2 1/99" to (20.0 to 0.3), "1x2 5/95" to (13.7 to 0.4),
                                     "1x2 10/90" to (10.5 to 0.6), "1x2 15/85" to (8.7 to 0.9),
                                     "1x2 20/80" to (7.4 to 1.1), "1x2 25/75" to (6.4 to 1.4),
                                     "1x2 30/70" to (5.6 to 1.7), "1x2 35/65" to (4.9 to 2.1),
                                     "1x2 40/60" to (4.3 to 2.5), "1x2 45/55" to (3.8 to 2.9))

/** perda entre a ENT e a saida [porta] (numero da porta no modulo: 2 = S1, 3 = S2...),
 *  como perda_splitter do PC: no balanceado e a mesma em todas; tipo desconhecido = 0 */
fun perdaSplitter(tipo: String, porta: Int): Double {
    val d = PERDA_SPLITTER_DESBAL_DB[tipo] ?: return PERDA_SPLITTER_DB[tipo] ?: 0.0
    return when (porta) { 2 -> d.first; 3 -> d.second; else -> 0.0 }
}
const val SENSIBILIDADE_ONU_DBM = -28.0
const val LIMIAR_ALERTA_DBM = -25.0
private const val MAX_NOS = 600
private const val MAX_PROFUNDIDADE = 14

/** "ok" / "alerta" / "critico" (faixas do GPON, iguais ao PC) */
fun classificarPotencia(dbm: Double?): String? = when {
    dbm == null -> null
    dbm < SENSIBILIDADE_ONU_DBM -> "critico"
    dbm < LIMIAR_ALERTA_DBM -> "alerta"
    else -> "ok"
}

/** -6.4 -> "-6,4 dBm" */
fun formatarDbm(dbm: Double) = "%+.1f dBm".format(java.util.Locale.US, dbm).replace(".", ",")
