package com.waspfiber.app

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/** Erro do servidor, ja com a mensagem pra pessoa.
 *  semConexao = nao chegou no servidor (internet, servidor fora). */
class ErroServidor(
    mensagem: String,
    val status: Int = 0,
    val semConexao: Boolean = false,
    val extra: JSONObject? = null,
) : Exception(mensagem)

data class Empresa(val id: String, val nome: String, val dominios: List<String>)

data class Cidade(val id: String, val nome: String, val uf: String, val titulo: String,
                  val diagramas: Int, val categoria: String = CATEGORIA_CIDADE) {
    val backbone get() = categoria == CATEGORIA_BACKBONE
}

const val CATEGORIA_CIDADE = "cidade"
const val CATEGORIA_BACKBONE = "backbone"

/** servidor antigo nao manda categoria: tudo e cidade */
fun categoriaDe(valor: String?) = if (valor == CATEGORIA_BACKBONE) CATEGORIA_BACKBONE else CATEGORIA_CIDADE

data class ItemDiagrama(
    val id: String, val titulo: String, val tipo: String, val endereco: String,
    val lat: Double?, val lon: Double?, val equipamentos: Int, val fusoes: Int,
    val alteradoPor: String, val modificado: Double, val versao: String,
    /** cabos deste local ligados a outro local (B0.48) */
    val cabos: List<CaboLigado> = emptyList(),
    /** alterado neste celular e ainda nao enviado (modo offline) */
    val pendente: Boolean = false,
    /** M0.36: fotos do local (POP/CEO/CTO), vistas no mapa */
    val imagens: List<InfoImagem> = emptyList(),
    /** M0.37: observacao do item (todos os tipos), quem escreveu e quando */
    val observacao: String = "", val observacaoPor: String = "", val observacaoEm: String = "",
    /** M1.5: id do poste onde este CEO / CTO / Reserva fica ("" = solto) */
    val poste: String = "",
    /** M1.5: no poste, os ids do que esta preso nele (preenchido por Postes.resolver) */
    val noPoste: List<String> = emptyList(),
    /** M1.5: sem vinculo, mas no mesmo lugar deste poste (ate Kml.RAIO_POSTE_M) - so pra mostrar */
    val juntoDe: String = "",
    /** M1.5: no poste, os ids do que esta no mesmo lugar sem estar preso */
    val noLocal: List<String> = emptyList(),
) {
    /** tudo o que aparece no poste: preso nele e so no mesmo lugar */
    val noLugar get() = noPoste + noLocal
    val semDiagrama get() = tipo in Tipos.semDiagrama
}

/** M1.5: o mesmo que o servidor faz (e repetido aqui pra lista guardada sem
 *  internet e servidor antigo): o que esta preso num poste fica na coordenada
 *  dele e o poste sabe o que tem. Vinculo com algo que nao e poste e ignorado. */
object Postes {
    fun resolver(itens: List<ItemDiagrama>): List<ItemDiagrama> {
        val postes = itens.filter { it.tipo == "POSTE" }.associateBy { it.id }
        val presos = HashMap<String, MutableList<String>>()
        val meio = itens.map { i ->
            val p = postes[i.poste]
            if (p == null || i.tipo !in Tipos.noPoste) i.copy(poste = "")
            else {
                presos.getOrPut(p.id) { mutableListOf() } += i.id
                if (p.lat != null && p.lon != null) i.copy(lat = p.lat, lon = p.lon) else i
            }
        }
        // o que nao esta preso mas fica no mesmo lugar do poste sumia embaixo do pino dele
        val comLugar = postes.values.filter { it.lat != null && it.lon != null }
        val juntos = HashMap<String, MutableList<String>>()
        val fim = meio.map { i ->
            if (i.tipo == "POSTE" || i.poste.isNotEmpty() || i.lat == null || i.lon == null || comLugar.isEmpty()) i
            else {
                val perto = comLugar.minByOrNull { Kml.distanciaM(i.lat, i.lon, it.lat!!, it.lon!!) }!!
                if (Kml.distanciaM(i.lat, i.lon, perto.lat!!, perto.lon!!) <= Kml.RAIO_POSTE_M) {
                    juntos.getOrPut(perto.id) { mutableListOf() } += i.id
                    i.copy(juntoDe = perto.id)
                } else i
            }
        }
        return fim.map {
            if (it.tipo == "POSTE") it.copy(noPoste = presos[it.id].orEmpty(), noLocal = juntos[it.id].orEmpty()) else it
        }
    }
}

data class CaboLigado(val id: String, val nome: String, val fibras: Int, val enlace: JSONObject) {
    val destino get() = enlace.optString("diagrama")
    val metros get() = enlace.optDouble("metros", 0.0).let { if (it.isNaN()) 0.0 else it }
}

data class Diagrama(val id: String, val conteudo: JSONObject, val versao: String)

data class Sessao(val token: String, val email: String, val nome: String, val papel: String,
                  val empresa: String, val empresaNome: String) {
    /** M0.11: "gestor" (liberado no PC) pode o mesmo que o admin */
    val admin get() = papel == "admin" || papel == "gestor"
}

/** A mesma API do programa de PC (servidor/waspfiber_servidor.py). */
object Api {
    /** endereco do servidor: fixo (o mesmo do programa de PC); vem do build -
     *  o APK de teste usa um servidor de teste */
    var servidor: String = BuildConfig.SERVIDOR
    var token: String? = null
    /** token de dispositivo: quem ja entrou deste celular nao e travado por um
     *  estranho errando a senha de proposito (o servidor conta os erros a parte) */
    var dispositivo: String? = null

    private suspend fun pedir(metodo: String, caminho: String, corpo: JSONObject? = null,
                              tempo: Int = 20000): JSONObject = withContext(Dispatchers.IO) {
        val conexao = try {
            URL(servidor + caminho).openConnection() as HttpURLConnection
        } catch (e: IOException) {
            throw ErroServidor("Sem conexão com o WaspFiber.", semConexao = true)
        }
        try {
            conexao.requestMethod = metodo
            conexao.connectTimeout = tempo
            conexao.readTimeout = tempo
            conexao.setRequestProperty("Accept", "application/json")
            token?.let { conexao.setRequestProperty("Authorization", "Bearer $it") }
            if (corpo != null) {
                conexao.doOutput = true
                conexao.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                conexao.outputStream.use { it.write(corpo.toString().toByteArray(Charsets.UTF_8)) }
            }
            val status = conexao.responseCode
            val fluxo = if (status in 200..299) conexao.inputStream else conexao.errorStream
            val texto = fluxo?.use { it.readBytes().toString(Charsets.UTF_8) } ?: ""
            val json = try { JSONObject(if (texto.isBlank()) "{}" else texto) } catch (e: Exception) { JSONObject() }
            if (status !in 200..299) throw ErroServidor(mensagemDeErro(json, status), status, extra = json)
            json
        } catch (e: ErroServidor) {
            throw e
        } catch (e: IOException) {
            throw ErroServidor("Sem conexão com o WaspFiber. Confira a internet.", semConexao = true)
        } finally {
            conexao.disconnect()
        }
    }

    private fun q(valor: String) = URLEncoder.encode(valor, "UTF-8")

    /** M1.6: o texto do erro pra pessoa: "erro" ou "mensagem" do servidor (ex.: conta sem
     *  confirmar o e-mail, 429 de muitas tentativas), senao um texto pelo status */
    fun mensagemDeErro(json: JSONObject, status: Int): String =
        json.optString("erro").ifBlank { json.optString("mensagem") }.ifBlank {
            when (status) {
                429 -> "Muitas tentativas. Espere um minuto e tente de novo."
                else -> "O servidor respondeu $status."
            }
        }

    /** M1.6: resposta sem o campo esperado (JSONException) vira um erro do servidor com
     *  mensagem amigavel, em vez de derrubar o app */
    inline fun <T> lerResposta(bloco: () -> T): T = try { bloco() } catch (e: org.json.JSONException) {
        throw ErroServidor("O servidor mandou uma resposta inesperada. Tente de novo; se continuar, atualize o app.")
    }

    // ---------------- contas ----------------
    /** M0.33: versoes publicadas no servidor (publico) - atualizacao automatica */
    suspend fun versao(): JSONObject = pedir("GET", "/api/versao", tempo = 10000)

    suspend fun empresas(): List<Empresa> {
        val r = pedir("GET", "/api/empresas")
        return lerResposta {
            val lista = r.getJSONArray("empresas")
            (0 until lista.length()).map { i ->
                val e = lista.getJSONObject(i)
                val d = e.getJSONArray("dominios")
                Empresa(e.getString("id"), e.getString("nome"), (0 until d.length()).map { d.getString(it) })
            }
        }
    }

    suspend fun entrar(email: String, senha: String): Sessao {
        val corpo = JSONObject().put("email", email).put("senha", senha)
        dispositivo?.let { corpo.put("dispositivo", it) }
        val r = pedir("POST", "/api/entrar", corpo)
        val tk = lerResposta { r.getString("token") }
        token = tk
        r.optString("dispositivo").takeIf { it.isNotEmpty() }?.let { dispositivo = it }
        return Sessao(tk, r.optString("usuario", email), r.optString("nome"),
                      r.optString("papel", "usuario"), r.optString("empresa"),
                      r.optString("empresa_nome"))
    }

    /** M1.4: a resposta inteira (status "ativo" = conta ja liberada, sem aprovacao). */
    suspend fun criarConta(nome: String, email: String, senha: String): JSONObject =
        pedir("POST", "/api/contas", JSONObject().put("nome", nome).put("email", email)
            .put("senha", senha))

    suspend fun conferir(): JSONObject = pedir("GET", "/api/eu")

    suspend fun sair() {
        try { pedir("POST", "/api/sair", JSONObject()) } catch (_: ErroServidor) { }
        token = null
    }

    // ---------------- cidades ----------------
    suspend fun cidades(): List<Cidade> {
        val r = pedir("GET", "/api/cidades")
        return lerResposta {
            val lista = r.getJSONArray("cidades")
            (0 until lista.length()).map { i -> cidadeDe(lista.getJSONObject(i)) }
        }
    }

    private fun cidadeDe(c: JSONObject) = Cidade(
        c.getString("id"), c.optString("nome"), c.optString("uf"),
        c.optString("titulo").ifBlank { c.optString("nome") }, c.optInt("diagramas"),
        categoriaDe(c.optString("categoria")))

    suspend fun criarCidade(nome: String, uf: String, categoria: String = CATEGORIA_CIDADE): Cidade =
        pedir("POST", "/api/cidades", JSONObject().put("nome", nome).put("uf", uf)
            .put("categoria", categoria)).let { r -> lerResposta { cidadeDe(r) } }.let {
            // servidor antigo ignora a categoria e devolve sem ela: mantem o que foi pedido
            if (it.categoria == categoria) it else it.copy(categoria = categoria)
        }

    // ---------------- diagramas ----------------
    suspend fun diagramas(cidadeId: String): List<ItemDiagrama> {
        val lista = diagramasJson(cidadeId)
        return lerResposta { (0 until lista.length()).map { i -> itemDe(lista.getJSONObject(i)) } }
    }

    /** a lista crua (o modo offline guarda ela) */
    suspend fun diagramasJson(cidadeId: String): JSONArray =
        pedir("GET", "/api/cidades/${q(cidadeId)}/diagramas").let { lerResposta { it.getJSONArray("diagramas") } }

    suspend fun cidadesJson(): JSONArray = pedir("GET", "/api/cidades").let { lerResposta { it.getJSONArray("cidades") } }

    // ---------------- M0.38: tracados (linhas do KML/KMZ) ----------------
    suspend fun tracadosJson(cidadeId: String): JSONArray =
        pedir("GET", "/api/cidades/${q(cidadeId)}/tracados").optJSONArray("tracados") ?: JSONArray()

    suspend fun adicionarTracados(cidadeId: String, lista: JSONArray): JSONObject =
        pedir("POST", "/api/cidades/${q(cidadeId)}/tracados", JSONObject().put("tracados", lista))

    /** M0.39: muda nome / cor / obs / pontos de um tracado */
    suspend fun alterarTracado(cidadeId: String, tracadoId: String, dados: JSONObject): JSONObject =
        pedir("PUT", "/api/cidades/${q(cidadeId)}/tracados/${q(tracadoId)}", dados)

    fun cidadeDeJson(c: JSONObject) = cidadeDe(c)

    fun itemDe(d: JSONObject): ItemDiagrama = lerResposta {
            ItemDiagrama(
                d.getString("id"), d.optString("titulo"), d.optString("tipo"),
                d.optString("endereco"),
                if (d.has("lat")) d.getDouble("lat") else null,
                if (d.has("lon")) d.getDouble("lon") else null,
                d.optInt("equipamentos"), d.optInt("fusoes"), d.optString("alterado_por"),
                d.optDouble("modificado", 0.0), d.optString("versao"),
                d.optJSONArray("cabos")?.let { cs ->
                    (0 until cs.length()).mapNotNull { k ->
                        val c = cs.getJSONObject(k)
                        c.optJSONObject("enlace")?.let { CaboLigado(c.optString("id"), c.optString("nome"), c.optInt("fibras"), it) }
                    }
                } ?: emptyList(),
                d.optBoolean("_pendente", false),
                InfoImagem.lista(d.optJSONArray("imagens")),
                d.optString("observacao"), d.optString("observacao_por"), d.optString("observacao_em"),
                d.optString("poste"))
    }

    suspend fun abrir(cidadeId: String, diagramaId: String): Diagrama {
        val r = pedir("GET", "/api/cidades/${q(cidadeId)}/diagramas/${q(diagramaId)}")
        return lerResposta { Diagrama(diagramaId, r.getJSONObject("conteudo"), r.getString("versao")) }
    }

    /** M1.6 (servidor B1.9): idCliente = o id local ("local-...") deste celular. Se a resposta
     *  se perder (timeout) e o pedido for repetido, o servidor devolve o mesmo diagrama
     *  (200, "repetido") em vez de criar outro. 200 e 201 sao sucesso. */
    suspend fun criarDiagrama(cidadeId: String, nome: String, conteudo: JSONObject, idCliente: String = ""): Diagrama =
        criarDiagramaR(cidadeId, nome, conteudo, idCliente).first

    /** o mesmo, dizendo se o servidor ja tinha este id_cliente ("repetido": nada novo foi criado) */
    suspend fun criarDiagramaR(cidadeId: String, nome: String, conteudo: JSONObject,
                               idCliente: String = ""): Pair<Diagrama, Boolean> {
        val corpo = JSONObject().put("nome", nome).put("conteudo", conteudo)
        if (idClienteValido(idCliente)) corpo.put("id_cliente", idCliente)
        val r = pedir("POST", "/api/cidades/${q(cidadeId)}/diagramas", corpo)
        return lerResposta { Diagrama(r.getString("id"), conteudo, r.get("versao").toString()) to r.optBoolean("repetido") }
    }

    /** o servidor aceita 1-100 caracteres [A-Za-z0-9._-] */
    fun idClienteValido(id: String) = id.matches(Regex("[A-Za-z0-9._-]{1,100}"))

    // ---------------- mapas sem internet (B0.49) ----------------
    suspend fun mapas(): List<MapaRemoto> {
        val l = pedir("GET", "/api/mapas").let { lerResposta { it.getJSONArray("mapas") } }
        return (0 until l.length()).map { i -> l.getJSONObject(i).let {
            lerResposta { MapaRemoto(it.getString("id"), it.optString("titulo"), it.optString("descricao"),
                       it.optLong("bytes"), it.optString("versao"),
                       normalizarSha256(it.opt("sha256") as? String)) } } }
    }

    /** baixa /api/mapas/<id> pra `parte`, continuando de onde parou (Range) */
    /** M0.41: o servidor antigo nao entende "bytes=N-M": volta pra uma conexao so */
    private class SemFaixas : Exception()

    /** o arquivo do mapa foi trocado no servidor no meio do download (ETag mudou) */
    class MapaMudou : Exception()

    const val MSG_MAPA_MUDOU = "O mapa mudou no servidor durante o download. Tente de novo."
    const val MSG_MAPA_CORROMPIDO = "O mapa baixado veio corrompido. Baixe de novo."

    /**
     * ETag do arquivo que esta sendo baixado: a primeira resposta define, as
     * outras (todas as faixas) tem que ser do mesmo arquivo. `aoDefinir` grava
     * a ETag junto da parte (pra continuar depois so se for o mesmo arquivo).
     */
    class EtagMapa(inicial: String = "", private val aoDefinir: (String) -> Unit = {}) {
        @Volatile var valor: String = inicial
            private set

        @Synchronized
        fun conferir(status: Int, pediuParcial: Boolean, etagResposta: String,
                     totalEsperado: Long, totalResposta: Long): RespostaMapa {
            val r = avaliarRespostaMapa(status, pediuParcial, valor, etagResposta, totalEsperado, totalResposta)
            if (r == RespostaMapa.OK && valor.isEmpty() && etagResposta.isNotEmpty()) {
                valor = etagResposta
                aoDefinir(etagResposta)
            }
            return r
        }
    }

    /** total do arquivo em "Content-Range: bytes a-b/TOTAL" (-1 se nao veio) */
    fun totalDoContentRange(cab: String?): Long =
        cab?.substringAfterLast('/', "")?.trim()?.toLongOrNull() ?: -1L

    /** ETag forte da resposta ("" se nao veio ou se e fraca) */
    fun etagForte(cab: String?): String {
        val e = cab?.trim().orEmpty()
        return if (e.startsWith("W/")) "" else e
    }

    const val CONEXOES_MAPA = 4

    /** faixas do arquivo: [inicio, fim (exclusivo), ja baixado ate] - uma por linha */
    fun lerFaixas(arq: File, total: Long): MutableList<LongArray>? {
        if (!arq.exists()) return null
        return try {
            val r = ArrayList<LongArray>()
            for (l in arq.readLines()) {
                val p = l.trim().split(" ")
                if (p.size != 3) continue
                val f = longArrayOf(p[0].toLong(), p[1].toLong(), p[2].toLong())
                if (f[0] < 0L || f[1] > total || f[2] < f[0] || f[2] > f[1]) return null
                r.add(f)
            }
            if (r.isEmpty()) null else r
        } catch (e: Exception) { null }
    }

    /** quanto do mapa ja chegou (pra mostrar a barra antes de continuar) */
    fun feitoDasFaixas(arq: File, total: Long): Long? {
        val fs = lerFaixas(arq, total) ?: return null
        var falta = 0L
        for (f in fs) falta += f[1] - f[2]
        return total - falta
    }

    private fun gravarFaixas(arq: File, fs: List<LongArray>) {
        val sb = StringBuilder()
        for (f in fs) sb.append(f[0]).append(' ').append(f[1]).append(' ').append(f[2]).append('\n')
        val tmp = File(arq.path + ".tmp")
        tmp.writeText(sb.toString())
        if (!tmp.renameTo(arq)) { arq.delete(); tmp.renameTo(arq) }
    }

    /**
     * M0.41: baixa o mapa em CONEXOES_MAPA faixas ao mesmo tempo, gravando direto
     * no lugar certo do arquivo (o Funnel limita cada conexao; 4 juntas ~3x mais
     * rapido). Retoma de onde parou ("parte.faixas" guarda onde cada uma esta).
     */
    suspend fun baixarMapa(id: String, parte: File, total: Long, etag: EtagMapa = EtagMapa(),
                           progresso: (Long, Long) -> Unit) {
        if (total <= 0L) { baixarMapaUmaConexao(id, parte, etag, progresso); return }
        val marcas = File(parte.path + ".faixas")
        try {
            withContext(Dispatchers.IO) { baixarEmFaixas(id, parte, marcas, total, etag, progresso) }
        } catch (e: SemFaixas) {
            marcas.delete(); parte.delete()
            baixarMapaUmaConexao(id, parte, etag, progresso)
        }
    }

    private suspend fun baixarEmFaixas(id: String, parte: File, marcas: File, total: Long, etag: EtagMapa,
                                       progresso: (Long, Long) -> Unit) {
        var fs: MutableList<LongArray>? = lerFaixas(marcas, total)
        if (fs == null || !parte.exists()) {
            // continua um download antigo (de uma conexao so): o comeco ja esta pronto
            val ja: Long = if (parte.exists() && !marcas.exists()) minOf(parte.length(), total) else 0L
            val novas = ArrayList<LongArray>()
            val resto: Long = total - ja
            val n: Int = if (resto < 4L * 1024 * 1024) 1 else CONEXOES_MAPA
            for (i in 0 until n) {
                val a: Long = ja + resto * i / n
                val b: Long = ja + resto * (i + 1) / n
                novas.add(longArrayOf(a, b, a))
            }
            fs = novas
        }
        val faixas: MutableList<LongArray> = fs
        java.io.RandomAccessFile(parte, "rw").use { if (it.length() != total) it.setLength(total) }
        gravarFaixas(marcas, faixas)
        val trava = Any()
        var ultimo = 0L
        fun avisar(forcar: Boolean) {
            var falta = 0L
            synchronized(trava) {
                for (f in faixas) falta += f[1] - f[2]
                val feito: Long = total - falta
                if (forcar || feito - ultimo > (1L shl 20)) {
                    ultimo = feito
                    gravarFaixas(marcas, faixas)
                    progresso(feito, total)
                }
            }
        }
        avisar(true)
        try {
            kotlinx.coroutines.coroutineScope {
                for (f in faixas) {
                    if (f[2] >= f[1]) continue
                    launch(Dispatchers.IO) { baixarFaixa(id, parte, f, total, etag, trava) { avisar(false) } }
                }
            }
        } catch (e: Throwable) {
            // M1.10: a conexao caiu - grava onde CADA faixa parou de verdade (antes so a
            // cada 1 MB do total: o que veio depois era baixado de novo, e uma faixa sem
            // marca recomecava do zero)
            try { synchronized(trava) { gravarFaixas(marcas, faixas) } } catch (_: IOException) { }
            throw e
        }
        avisar(true)
        marcas.delete()
    }

    private suspend fun baixarFaixa(id: String, parte: File, f: LongArray, total: Long, etag: EtagMapa, trava: Any,
                                    andou: () -> Unit) = withContext(Dispatchers.IO) {
        val c = try { URL(servidor + "/api/mapas/" + q(id)).openConnection() as HttpURLConnection }
                catch (e: IOException) { throw ErroServidor("Sem conexão com o WaspFiber.", semConexao = true) }
        try {
            c.connectTimeout = 20000; c.readTimeout = 60000
            token?.let { c.setRequestProperty("Authorization", "Bearer $it") }
            c.setRequestProperty("Range", "bytes=${f[2]}-${f[1] - 1}")
            // so aceita a faixa se o arquivo ainda for o mesmo (senao o servidor manda o arquivo todo, 200)
            etag.valor.takeIf { it.isNotEmpty() }?.let { c.setRequestProperty("If-Range", it) }
            val st = c.responseCode
            if (st != 200 && st != 206) {
                val txt = c.errorStream?.use { it.readBytes().toString(Charsets.UTF_8) } ?: ""
                val j = try { JSONObject(txt) } catch (e: Exception) { JSONObject() }
                throw ErroServidor(j.optString("erro").ifBlank { "O servidor respondeu $st." }, st)
            }
            val pediuParcial = f[2] > 0L || f[1] < total
            val totalResp = if (st == 206) totalDoContentRange(c.getHeaderField("Content-Range")) else c.contentLengthLong
            when (etag.conferir(st, pediuParcial, etagForte(c.getHeaderField("ETag")), total, totalResp)) {
                RespostaMapa.MUDOU -> throw MapaMudou()
                RespostaMapa.SEM_FAIXAS -> throw SemFaixas()
                RespostaMapa.OK -> {}
            }
            java.io.RandomAccessFile(parte, "rw").use { sai ->
                sai.seek(f[2])
                c.inputStream.use { ent ->
                    val buf = ByteArray(1 shl 16)
                    while (true) {
                        ensureActive()
                        val pos: Long = synchronized(trava) { f[2] }
                        val quer: Int = minOf(buf.size.toLong(), f[1] - pos).toInt()
                        if (quer <= 0) break
                        val n = ent.read(buf, 0, quer)
                        if (n < 0) break
                        sai.write(buf, 0, n)
                        synchronized(trava) { f[2] = pos + n }
                        andou()
                    }
                }
            }
            if (f[2] < f[1]) throw ErroServidor("Download incompleto.", semConexao = true)
        } catch (e: ErroServidor) { throw e
        } catch (e: SemFaixas) { throw e
        } catch (e: MapaMudou) { throw e
        } catch (e: IOException) { throw ErroServidor("Sem conexão com o WaspFiber.", semConexao = true)
        } finally { c.disconnect() }
    }

    suspend fun baixarMapaUmaConexao(id: String, parte: File, etag: EtagMapa = EtagMapa(),
                                     progresso: (Long, Long) -> Unit) = withContext(Dispatchers.IO) {
        val inicio = if (parte.exists()) parte.length() else 0L
        val c = try { URL(servidor + "/api/mapas/" + q(id)).openConnection() as HttpURLConnection }
                catch (e: IOException) { throw ErroServidor("Sem conexão com o WaspFiber.", semConexao = true) }
        try {
            c.connectTimeout = 20000; c.readTimeout = 60000
            token?.let { c.setRequestProperty("Authorization", "Bearer $it") }
            if (inicio > 0) {
                c.setRequestProperty("Range", "bytes=$inicio-")
                etag.valor.takeIf { it.isNotEmpty() }?.let { c.setRequestProperty("If-Range", it) }
            }
            val st = c.responseCode
            if (st == 416) return@withContext           // ja estava completo
            if (st != 200 && st != 206) {
                val txt = c.errorStream?.use { it.readBytes().toString(Charsets.UTF_8) } ?: ""
                val j = try { JSONObject(txt) } catch (e: Exception) { JSONObject() }
                throw ErroServidor(j.optString("erro").ifBlank { "O servidor respondeu $st." }, st)
            }
            // sem ETag guardada, um 200 aqui e o servidor antigo: grava do comeco (como antes);
            // com ETag guardada, 200 = o If-Range falhou (o arquivo mudou)
            if (etag.conferir(st, inicio > 0 && etag.valor.isNotEmpty(), etagForte(c.getHeaderField("ETag")),
                              -1L, -1L) != RespostaMapa.OK) throw MapaMudou()
            val continuar = st == 206
            val total = (if (continuar) inicio else 0L) + c.contentLengthLong.coerceAtLeast(0)
            var feito = if (continuar) inicio else 0L
            java.io.FileOutputStream(parte, continuar).use { sai ->
                c.inputStream.use { ent ->
                    val buf = ByteArray(1 shl 16)
                    var ultimo = 0L
                    while (true) {
                        ensureActive()
                        val n = ent.read(buf)
                        if (n < 0) break
                        sai.write(buf, 0, n); feito += n
                        if (feito - ultimo > (1 shl 20)) { progresso(feito, total); ultimo = feito }
                    }
                }
            }
            progresso(feito, total)
            if (total > 0 && feito < total) throw ErroServidor("Download incompleto.", semConexao = true)
        } catch (e: ErroServidor) { throw e
        } catch (e: MapaMudou) { throw e
        } catch (e: IOException) { throw ErroServidor("Sem conexão com o WaspFiber.", semConexao = true)
        } finally { c.disconnect() }
    }

    /**
     * Baixa o mapa `m` com seguranca: continua a parte so se ela for do mesmo
     * arquivo (mesma versao e ETag guardada em `marca`), manda If-Range em toda
     * faixa e, se o arquivo mudar no servidor no meio, joga a parte fora e
     * comeca do zero UMA vez (com a lista do servidor de novo: tamanho/sha256
     * novos). No fim confere o SHA-256 (se o servidor mandou). Devolve o mapa
     * que de fato foi baixado (a versao pode ter mudado no recomeco).
     */
    suspend fun baixarMapaConferido(
        m: MapaRemoto, parte: File, marca: File,
        relistar: suspend () -> MapaRemoto? = { mapas().firstOrNull { it.id == m.id } },
        progresso: (Long, Long) -> Unit,
    ): MapaRemoto = withContext(Dispatchers.IO) {
        val faixas = File(parte.path + ".faixas")
        fun jogarFora() { parte.delete(); faixas.delete(); marca.delete() }
        var atual = m
        var recomecou = false
        while (true) {
            val guardada = try { if (marca.exists()) lerMarcaMapa(marca.readText()) else null } catch (e: IOException) { null }
            val continuar = podeContinuarMapa(guardada, atual.versao)
            // parte de outra versao, de marca antiga (sem ETag) ou sem marca: nao da pra confiar
            if (!continuar) { parte.delete(); faixas.delete() }
            val versao = atual.versao
            val etag = EtagMapa(if (continuar) guardada!!.etag else "") { e ->
                marca.writeText(textoMarcaMapa(MarcaMapa(versao, e)))
            }
            marca.writeText(textoMarcaMapa(MarcaMapa(versao, etag.valor)))
            try {
                baixarMapa(atual.id, parte, atual.bytes, etag, progresso)
                break
            } catch (e: MapaMudou) {
                jogarFora()
                if (recomecou) throw ErroServidor(MSG_MAPA_MUDOU)
                recomecou = true
                atual = relistar() ?: throw ErroServidor(MSG_MAPA_MUDOU)
                progresso(0L, atual.bytes)
            }
        }
        if (atual.sha256.isNotBlank()) {
            val ok = parte.inputStream().use { ent -> confereSha256(ent, atual.sha256) { ensureActive() } }
            if (!ok) { jogarFora(); throw ErroServidor(MSG_MAPA_CORROMPIDO) }
        }
        atual
    }

    suspend fun salvar(cidadeId: String, diagramaId: String, conteudo: JSONObject,
                       versaoBase: String, forcar: Boolean = false): String =
        pedir("PUT", "/api/cidades/${q(cidadeId)}/diagramas/${q(diagramaId)}",
              JSONObject().put("conteudo", conteudo).put("versao_base", versaoBase)
                  .put("forcar", forcar)
                  .put("com_imagens", true)).let { lerResposta { it.get("versao").toString() } }   // M0.35: conheco "imagens"

    // ---------------- imagens dos equipamentos (M0.35) ----------------
    private suspend fun bruto(metodo: String, caminho: String, corpo: ByteArray?, tipo: String = ""): ByteArray =
        withContext(Dispatchers.IO) {
            val c = try { URL(servidor + caminho).openConnection() as HttpURLConnection }
                    catch (e: IOException) { throw ErroServidor("Sem conexão com o WaspFiber.", semConexao = true) }
            try {
                c.requestMethod = metodo
                c.connectTimeout = 20000
                c.readTimeout = 60000
                token?.let { c.setRequestProperty("Authorization", "Bearer $it") }
                if (corpo != null) {
                    c.doOutput = true
                    c.setFixedLengthStreamingMode(corpo.size)
                    c.setRequestProperty("Content-Type", tipo)
                    c.outputStream.use { it.write(corpo) }
                }
                val status = c.responseCode
                val dados = (if (status in 200..299) c.inputStream else c.errorStream)?.use { it.readBytes() } ?: ByteArray(0)
                if (status !in 200..299) {
                    val json = try { JSONObject(dados.toString(Charsets.UTF_8)) } catch (e: Exception) { JSONObject() }
                    throw ErroServidor(mensagemDeErro(json, status), status, extra = json)
                }
                dados
            } catch (e: ErroServidor) { throw e
            } catch (e: IOException) { throw ErroServidor("Sem conexão com o WaspFiber.", semConexao = true)
            } finally { c.disconnect() }
        }

    /** sobe a imagem (JPG/PNG); devolve o id (sha256.ext, o mesmo que Imagens.idDe) */
    suspend fun enviarImagem(bytes: ByteArray): String =
        bruto("POST", "/api/imagens", bytes, if (Imagens.tipo(bytes) == "png") "image/png" else "image/jpeg")
            .let { lerResposta { JSONObject(it.toString(Charsets.UTF_8)).getString("id") } }

    suspend fun baixarImagem(id: String): ByteArray = bruto("GET", "/api/imagens/${q(id)}", null)

    // ---------------- fotos do local (M0.36 / servidor B0.87) ----------------
    suspend fun anexarFotoLocal(cidadeId: String, diagramaId: String, img: InfoImagem): List<InfoImagem> =
        InfoImagem.lista(pedir("POST", "/api/cidades/${q(cidadeId)}/diagramas/${q(diagramaId)}/imagens",
                               JSONObject().put("imagem", img.json())).optJSONArray("imagens"))

    /** M0.37: observacao do item (nao muda a versao do diagrama) */
    suspend fun observacaoLocal(cidadeId: String, diagramaId: String, texto: String): JSONObject =
        pedir("PUT", "/api/cidades/${q(cidadeId)}/diagramas/${q(diagramaId)}/observacao",
              JSONObject().put("texto", texto))

    /** M1.5: exclui o local (no servidor vai pra lixeira da cidade).
     *  M1.6 (servidor B1.9): versaoBase = a versao que este celular conhecia; se o local mudou
     *  depois dela, o servidor recusa com 409 (vira conflito, nao some o trabalho de outro). */
    suspend fun excluirDiagrama(cidadeId: String, diagramaId: String, versaoBase: String = "") {
        val vb = if (versaoBase.isNotEmpty()) "?versao_base=${q(versaoBase)}" else ""
        pedir("DELETE", "/api/cidades/${q(cidadeId)}/diagramas/${q(diagramaId)}$vb")
    }

    suspend fun removerFotoLocal(cidadeId: String, diagramaId: String, id: String): List<InfoImagem> =
        InfoImagem.lista(pedir("DELETE", "/api/cidades/${q(cidadeId)}/diagramas/${q(diagramaId)}/imagens/${q(id)}")
                             .optJSONArray("imagens"))
}

/** O "local" dentro do diagrama (o mesmo do programa de PC). */
object Local {
    fun novoDiagrama(tipo: String, nome: String, cidade: String, endereco: String,
                     lat: Double?, lon: Double?, obs: String = "", poste: String = ""): JSONObject {
        val local = JSONObject().put("tipo", tipo).put("nome", nome).put("cidade", cidade)
            .put("endereco", endereco).put("obs", obs)
            .put("poste", if (tipo in Tipos.noPoste) poste else "")
            .put("lat", lat ?: JSONObject.NULL).put("lon", lon ?: JSONObject.NULL)
        return JSONObject().put("versao", "M0.1").put("local", local)
            .put("equipamentos", JSONArray()).put("fusoes", JSONArray())
            .put("_contador", 0).put("_contador_fusao", 0).put("_contador_ordem", 0)
    }

    /** poste: null = deixa o vinculo como esta (so some se o tipo nao vai em poste) */
    fun atualizar(conteudo: JSONObject, tipo: String, nome: String, endereco: String,
                  lat: Double?, lon: Double?, poste: String? = null): JSONObject {
        val local = conteudo.optJSONObject("local") ?: JSONObject()
        local.put("tipo", tipo).put("nome", nome).put("endereco", endereco)
            .put("lat", lat ?: JSONObject.NULL).put("lon", lon ?: JSONObject.NULL)
        if (poste != null) local.put("poste", poste)
        if (tipo !in Tipos.noPoste) local.put("poste", "")
        conteudo.put("local", local)
        return conteudo
    }
}

// ---------------- download seguro do mapa (sem Android, testavel) ----------------

/** o que fazer com a resposta de uma faixa do mapa */
enum class RespostaMapa { OK, MUDOU, SEM_FAIXAS }

/**
 * Decide se a resposta de /api/mapas/<id> serve:
 * - ETag diferente da guardada, ou tamanho total diferente do esperado: o arquivo mudou (MUDOU);
 * - 200 quando pedimos so um pedaco: com ETag guardada o servidor ignorou o Range
 *   por causa do If-Range (MUDOU); sem ETag e o servidor antigo que nao entende faixas (SEM_FAIXAS).
 * total*: -1 = nao se sabe (nao confere).
 */
fun avaliarRespostaMapa(status: Int, pediuParcial: Boolean, etagGuardada: String, etagResposta: String,
                        totalEsperado: Long = -1L, totalResposta: Long = -1L): RespostaMapa {
    if (etagGuardada.isNotEmpty() && etagResposta != etagGuardada) return RespostaMapa.MUDOU
    if (status == 200 && pediuParcial) {
        return if (etagGuardada.isNotEmpty()) RespostaMapa.MUDOU else RespostaMapa.SEM_FAIXAS
    }
    if (totalEsperado > 0L && totalResposta >= 0L && totalResposta != totalEsperado) return RespostaMapa.MUDOU
    return RespostaMapa.OK
}

/** o que fica em "<id>.map.parte.versao": a versao do mapa e a ETag do arquivo baixado */
data class MarcaMapa(val versao: String, val etag: String)

/** formato novo: "versao\netag\n". A marca antiga (so a versao, sem ETag) volta null. */
fun lerMarcaMapa(texto: String): MarcaMapa? {
    val linhas = texto.split('\n').map { it.trimEnd('\r') }
    if (linhas.size < 2) return null
    return MarcaMapa(linhas[0], linhas[1].trim())
}

fun textoMarcaMapa(m: MarcaMapa) = m.versao + "\n" + m.etag + "\n"

/** a parte que esta no celular pode continuar? (mesma versao e com a ETag do arquivo) */
fun podeContinuarMapa(marca: MarcaMapa?, versao: String) =
    marca != null && marca.versao == versao && marca.etag.isNotEmpty()

/** sha256 da lista do servidor: so vale 64 hex; ausente/null/vazio (ainda calculando) vira "" */
fun normalizarSha256(v: String?): String {
    val s = v?.trim()?.lowercase().orEmpty()
    return if (s.matches(Regex("[0-9a-f]{64}"))) s else ""
}

/** SHA-256 (hex minusculo) lendo aos poucos; `aCada` roda a cada bloco (pra cancelar) */
fun sha256Hex(ent: java.io.InputStream, aCada: () -> Unit = {}): String {
    val md = java.security.MessageDigest.getInstance("SHA-256")
    val buf = ByteArray(1 shl 16)
    while (true) {
        aCada()
        val n = ent.read(buf)
        if (n < 0) break
        md.update(buf, 0, n)
    }
    return md.digest().joinToString("") { "%02x".format(it) }
}

/** confere o arquivo com o sha256 da lista; sem sha256 (servidor ainda calculando) passa */
fun confereSha256(ent: java.io.InputStream, esperado: String, aCada: () -> Unit = {}): Boolean {
    val e = esperado.trim().lowercase()
    if (e.isEmpty()) return true
    return sha256Hex(ent, aCada) == e
}
