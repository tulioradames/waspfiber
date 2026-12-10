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
) {
    val semDiagrama get() = tipo in Tipos.semDiagrama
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
            if (status !in 200..299) {
                throw ErroServidor(json.optString("erro").ifBlank { "O servidor respondeu $status." },
                                   status, extra = json)
            }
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

    // ---------------- contas ----------------
    /** M0.33: versoes publicadas no servidor (publico) - atualizacao automatica */
    suspend fun versao(): JSONObject = pedir("GET", "/api/versao", tempo = 10000)

    suspend fun empresas(): List<Empresa> {
        val lista = pedir("GET", "/api/empresas").getJSONArray("empresas")
        return (0 until lista.length()).map { i ->
            val e = lista.getJSONObject(i)
            val d = e.getJSONArray("dominios")
            Empresa(e.getString("id"), e.getString("nome"), (0 until d.length()).map { d.getString(it) })
        }
    }

    suspend fun entrar(email: String, senha: String): Sessao {
        val corpo = JSONObject().put("email", email).put("senha", senha)
        dispositivo?.let { corpo.put("dispositivo", it) }
        val r = pedir("POST", "/api/entrar", corpo)
        token = r.getString("token")
        r.optString("dispositivo").takeIf { it.isNotEmpty() }?.let { dispositivo = it }
        return Sessao(r.getString("token"), r.optString("usuario", email), r.optString("nome"),
                      r.optString("papel", "usuario"), r.optString("empresa"),
                      r.optString("empresa_nome"))
    }

    suspend fun criarConta(nome: String, email: String, senha: String): String =
        pedir("POST", "/api/contas", JSONObject().put("nome", nome).put("email", email)
            .put("senha", senha)).optString("empresa_nome")

    suspend fun conferir(): JSONObject = pedir("GET", "/api/eu")

    suspend fun sair() {
        try { pedir("POST", "/api/sair", JSONObject()) } catch (_: ErroServidor) { }
        token = null
    }

    // ---------------- cidades ----------------
    suspend fun cidades(): List<Cidade> {
        val lista = pedir("GET", "/api/cidades").getJSONArray("cidades")
        return (0 until lista.length()).map { i -> cidadeDe(lista.getJSONObject(i)) }
    }

    private fun cidadeDe(c: JSONObject) = Cidade(
        c.getString("id"), c.optString("nome"), c.optString("uf"),
        c.optString("titulo").ifBlank { c.optString("nome") }, c.optInt("diagramas"),
        categoriaDe(c.optString("categoria")))

    suspend fun criarCidade(nome: String, uf: String, categoria: String = CATEGORIA_CIDADE): Cidade =
        cidadeDe(pedir("POST", "/api/cidades", JSONObject().put("nome", nome).put("uf", uf)
            .put("categoria", categoria))).let {
            // servidor antigo ignora a categoria e devolve sem ela: mantem o que foi pedido
            if (it.categoria == categoria) it else it.copy(categoria = categoria)
        }

    // ---------------- diagramas ----------------
    suspend fun diagramas(cidadeId: String): List<ItemDiagrama> {
        val lista = diagramasJson(cidadeId)
        return (0 until lista.length()).map { i -> itemDe(lista.getJSONObject(i)) }
    }

    /** a lista crua (o modo offline guarda ela) */
    suspend fun diagramasJson(cidadeId: String): JSONArray =
        pedir("GET", "/api/cidades/${q(cidadeId)}/diagramas").getJSONArray("diagramas")

    suspend fun cidadesJson(): JSONArray = pedir("GET", "/api/cidades").getJSONArray("cidades")

    // ---------------- M0.38: tracados (linhas do KML/KMZ) ----------------
    suspend fun tracadosJson(cidadeId: String): JSONArray =
        pedir("GET", "/api/cidades/${q(cidadeId)}/tracados").optJSONArray("tracados") ?: JSONArray()

    suspend fun adicionarTracados(cidadeId: String, lista: JSONArray): JSONObject =
        pedir("POST", "/api/cidades/${q(cidadeId)}/tracados", JSONObject().put("tracados", lista))

    /** M0.39: muda nome / cor / obs / pontos de um tracado */
    suspend fun alterarTracado(cidadeId: String, tracadoId: String, dados: JSONObject): JSONObject =
        pedir("PUT", "/api/cidades/${q(cidadeId)}/tracados/${q(tracadoId)}", dados)

    fun cidadeDeJson(c: JSONObject) = cidadeDe(c)

    fun itemDe(d: JSONObject): ItemDiagrama {
            return ItemDiagrama(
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
                d.optString("observacao"), d.optString("observacao_por"), d.optString("observacao_em"))
    }

    suspend fun abrir(cidadeId: String, diagramaId: String): Diagrama {
        val r = pedir("GET", "/api/cidades/${q(cidadeId)}/diagramas/${q(diagramaId)}")
        return Diagrama(diagramaId, r.getJSONObject("conteudo"), r.getString("versao"))
    }

    suspend fun criarDiagrama(cidadeId: String, nome: String, conteudo: JSONObject): Diagrama {
        val r = pedir("POST", "/api/cidades/${q(cidadeId)}/diagramas",
                      JSONObject().put("nome", nome).put("conteudo", conteudo))
        return Diagrama(r.getString("id"), conteudo, r.getString("versao"))
    }

    // ---------------- mapas sem internet (B0.49) ----------------
    suspend fun mapas(): List<MapaRemoto> {
        val l = pedir("GET", "/api/mapas").getJSONArray("mapas")
        return (0 until l.length()).map { i -> l.getJSONObject(i).let {
            MapaRemoto(it.getString("id"), it.optString("titulo"), it.optString("descricao"),
                       it.optLong("bytes"), it.optString("versao")) } }
    }

    /** baixa /api/mapas/<id> pra `parte`, continuando de onde parou (Range) */
    /** M0.41: o servidor antigo nao entende "bytes=N-M": volta pra uma conexao so */
    private class SemFaixas : Exception()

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
    suspend fun baixarMapa(id: String, parte: File, total: Long, progresso: (Long, Long) -> Unit) {
        if (total <= 0L) { baixarMapaUmaConexao(id, parte, progresso); return }
        val marcas = File(parte.path + ".faixas")
        try {
            withContext(Dispatchers.IO) { baixarEmFaixas(id, parte, marcas, total, progresso) }
        } catch (e: SemFaixas) {
            marcas.delete(); parte.delete()
            baixarMapaUmaConexao(id, parte, progresso)
        }
    }

    private suspend fun baixarEmFaixas(id: String, parte: File, marcas: File, total: Long,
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
        kotlinx.coroutines.coroutineScope {
            for (f in faixas) {
                if (f[2] >= f[1]) continue
                launch(Dispatchers.IO) { baixarFaixa(id, parte, f, total, trava) { avisar(false) } }
            }
        }
        avisar(true)
        marcas.delete()
    }

    private suspend fun baixarFaixa(id: String, parte: File, f: LongArray, total: Long, trava: Any,
                                    andou: () -> Unit) = withContext(Dispatchers.IO) {
        val c = try { URL(servidor + "/api/mapas/" + q(id)).openConnection() as HttpURLConnection }
                catch (e: IOException) { throw ErroServidor("Sem conexão com o WaspFiber.", semConexao = true) }
        try {
            c.connectTimeout = 20000; c.readTimeout = 60000
            token?.let { c.setRequestProperty("Authorization", "Bearer $it") }
            c.setRequestProperty("Range", "bytes=${f[2]}-${f[1] - 1}")
            val st = c.responseCode
            if (st == 200 && (f[2] > 0L || f[1] < total)) throw SemFaixas()
            if (st != 200 && st != 206) {
                val txt = c.errorStream?.use { it.readBytes().toString(Charsets.UTF_8) } ?: ""
                val j = try { JSONObject(txt) } catch (e: Exception) { JSONObject() }
                throw ErroServidor(j.optString("erro").ifBlank { "O servidor respondeu $st." }, st)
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
        } catch (e: IOException) { throw ErroServidor("Sem conexão com o WaspFiber.", semConexao = true)
        } finally { c.disconnect() }
    }

    suspend fun baixarMapaUmaConexao(id: String, parte: File, progresso: (Long, Long) -> Unit) = withContext(Dispatchers.IO) {
        val inicio = if (parte.exists()) parte.length() else 0L
        val c = try { URL(servidor + "/api/mapas/" + q(id)).openConnection() as HttpURLConnection }
                catch (e: IOException) { throw ErroServidor("Sem conexão com o WaspFiber.", semConexao = true) }
        try {
            c.connectTimeout = 20000; c.readTimeout = 60000
            token?.let { c.setRequestProperty("Authorization", "Bearer $it") }
            if (inicio > 0) c.setRequestProperty("Range", "bytes=$inicio-")
            val st = c.responseCode
            if (st == 416) return@withContext           // ja estava completo
            if (st != 200 && st != 206) {
                val txt = c.errorStream?.use { it.readBytes().toString(Charsets.UTF_8) } ?: ""
                val j = try { JSONObject(txt) } catch (e: Exception) { JSONObject() }
                throw ErroServidor(j.optString("erro").ifBlank { "O servidor respondeu $st." }, st)
            }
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
        } catch (e: IOException) { throw ErroServidor("Sem conexão com o WaspFiber.", semConexao = true)
        } finally { c.disconnect() }
    }

    suspend fun salvar(cidadeId: String, diagramaId: String, conteudo: JSONObject,
                       versaoBase: String, forcar: Boolean = false): String =
        pedir("PUT", "/api/cidades/${q(cidadeId)}/diagramas/${q(diagramaId)}",
              JSONObject().put("conteudo", conteudo).put("versao_base", versaoBase)
                  .put("forcar", forcar)
                  .put("com_imagens", true)).getString("versao")   // M0.35: conheco "imagens"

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
                    throw ErroServidor(json.optString("erro").ifBlank { "O servidor respondeu $status." }, status, extra = json)
                }
                dados
            } catch (e: ErroServidor) { throw e
            } catch (e: IOException) { throw ErroServidor("Sem conexão com o WaspFiber.", semConexao = true)
            } finally { c.disconnect() }
        }

    /** sobe a imagem (JPG/PNG); devolve o id (sha256.ext, o mesmo que Imagens.idDe) */
    suspend fun enviarImagem(bytes: ByteArray): String =
        JSONObject(bruto("POST", "/api/imagens", bytes,
                         if (Imagens.tipo(bytes) == "png") "image/png" else "image/jpeg").toString(Charsets.UTF_8))
            .getString("id")

    suspend fun baixarImagem(id: String): ByteArray = bruto("GET", "/api/imagens/${q(id)}", null)

    // ---------------- fotos do local (M0.36 / servidor B0.87) ----------------
    suspend fun anexarFotoLocal(cidadeId: String, diagramaId: String, img: InfoImagem): List<InfoImagem> =
        InfoImagem.lista(pedir("POST", "/api/cidades/${q(cidadeId)}/diagramas/${q(diagramaId)}/imagens",
                               JSONObject().put("imagem", img.json())).optJSONArray("imagens"))

    /** M0.37: observacao do item (nao muda a versao do diagrama) */
    suspend fun observacaoLocal(cidadeId: String, diagramaId: String, texto: String): JSONObject =
        pedir("PUT", "/api/cidades/${q(cidadeId)}/diagramas/${q(diagramaId)}/observacao",
              JSONObject().put("texto", texto))

    suspend fun removerFotoLocal(cidadeId: String, diagramaId: String, id: String): List<InfoImagem> =
        InfoImagem.lista(pedir("DELETE", "/api/cidades/${q(cidadeId)}/diagramas/${q(diagramaId)}/imagens/${q(id)}")
                             .optJSONArray("imagens"))
}

/** O "local" dentro do diagrama (o mesmo do programa de PC). */
object Local {
    fun novoDiagrama(tipo: String, nome: String, cidade: String, endereco: String,
                     lat: Double?, lon: Double?, obs: String = ""): JSONObject {
        val local = JSONObject().put("tipo", tipo).put("nome", nome).put("cidade", cidade)
            .put("endereco", endereco).put("obs", obs)
            .put("lat", lat ?: JSONObject.NULL).put("lon", lon ?: JSONObject.NULL)
        return JSONObject().put("versao", "M0.1").put("local", local)
            .put("equipamentos", JSONArray()).put("fusoes", JSONArray())
            .put("_contador", 0).put("_contador_fusao", 0).put("_contador_ordem", 0)
    }

    fun atualizar(conteudo: JSONObject, tipo: String, nome: String, endereco: String,
                  lat: Double?, lon: Double?): JSONObject {
        val local = conteudo.optJSONObject("local") ?: JSONObject()
        local.put("tipo", tipo).put("nome", nome).put("endereco", endereco)
            .put("lat", lat ?: JSONObject.NULL).put("lon", lon ?: JSONObject.NULL)
        conteudo.put("local", local)
        return conteudo
    }
}
