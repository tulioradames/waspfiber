package com.waspfiber.app

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** um diagrama alterado (ou criado) neste celular sem internet */
data class Pendente(val cidade: String, val diagrama: String, val titulo: String, val criar: Boolean,
                    val conflito: String, val erro: String, val quando: Long,
                    /** M1.5: exclusao feita sem internet, esperando ir ao servidor */
                    val excluir: Boolean = false,
                    /** M1.6: o local foi excluido no servidor (ex.: no PC) antes desta alteracao subir */
                    val apagado: Boolean = false)

/** o que as telas mostram sobre o modo offline */
object EstadoOffline {
    var semConexao by mutableStateOf(false)
    var pendentes by mutableStateOf<List<Pendente>>(emptyList())
    var enviando by mutableStateOf(false)
    /** quando a copia local mostrada foi baixada (ms), so pra mensagem */
    var baixadoEm by mutableStateOf(0L)
    /** sobe a cada envio que muda dados no servidor: as telas recarregam */
    var rodada by mutableStateOf(0)
    /** M0.17: local recem-criado; o mapa abre o cartao dele ao voltar */
    var recemCriado by mutableStateOf("")
    /** M1.6: fotos que o servidor recusou (ex.: grande demais): "" = nenhuma */
    var fotosRecusadas by mutableStateOf("")
}

class Salvo(val versao: String, val enviado: Boolean)

/** M1.6: troca de ids nos diagramas guardados (sem Android, testavel). Quando um local criado
 *  sem internet ganha o id do servidor, o que aponta pra ele (cabo ligado, poste) passa a
 *  apontar pro id novo. */
object Referencias {
    /** conteudo do diagrama: local.poste e equipamentos[].enlace.diagrama. Devolve se mudou. */
    fun trocar(c: JSONObject, ids: Map<String, String>): Boolean {
        if (ids.isEmpty()) return false
        var mudou = false
        c.optJSONObject("local")?.let { l ->
            val p = l.optString("poste")
            if (p.isNotEmpty()) ids[p]?.let { l.put("poste", it); mudou = true }
        }
        val eqs = c.optJSONArray("equipamentos")
        if (eqs != null) for (i in 0 until eqs.length()) eqs.optJSONObject(i)?.optJSONObject("enlace")?.let { e ->
            val d = e.optString("diagrama")
            if (d.isNotEmpty()) ids[d]?.let { e.put("diagrama", it); mudou = true }
        }
        return mudou
    }

    /** item da lista guardada (o resumo do servidor): "poste" e cabos[].enlace.diagrama */
    fun trocarNoResumo(item: JSONObject, ids: Map<String, String>): Boolean {
        if (ids.isEmpty()) return false
        var mudou = false
        val p = item.optString("poste")
        if (p.isNotEmpty()) ids[p]?.let { item.put("poste", it); mudou = true }
        val cabos = item.optJSONArray("cabos")
        if (cabos != null) for (i in 0 until cabos.length()) cabos.optJSONObject(i)?.optJSONObject("enlace")?.let { e ->
            val d = e.optString("diagrama")
            if (d.isNotEmpty()) ids[d]?.let { e.put("diagrama", it); mudou = true }
        }
        return mudou
    }

    /** ordem de envio da fila: criacoes antes das alteracoes; entre as criacoes os postes
     *  primeiro (o que fica preso neles precisa do id do servidor); depois por quando */
    val ordemEnvio: Comparator<JSONObject> = compareBy(
        { !it.optBoolean("criar") },
        { it.optJSONObject("conteudo")?.optJSONObject("local")?.optString("tipo") != "POSTE" },
        { it.optLong("quando") })

    /** poste com id local (ainda nao criado no servidor) de que este diagrama depende; "" = nenhum */
    fun posteLocal(c: JSONObject, prefixo: String): String =
        c.optJSONObject("local")?.optString("poste")?.takeIf { it.startsWith(prefixo) }.orEmpty()
}

/**
 * Modo offline (M0.8): as telas falam com o Repo, nao direto com a Api.
 *  - com internet: vai ao servidor e guarda uma copia no celular;
 *  - sem internet: le a copia; salvar/criar vai pra uma fila no celular;
 *  - quando a internet volta: envia a fila sozinho. Se alguem salvou o
 *    mesmo diagrama antes (409), vira um conflito pra pessoa decidir.
 * Tudo fica em files/offline/<empresa>/ (cada empresa separada).
 * M1.6: o disco e lido/gravado fora da thread da tela (Dispatchers.IO).
 */
object Repo {
    private var base: File? = null
    private val trava = Mutex()
    /** M1.6: toda escrita/apagamento dos arquivos da fila passa por aqui: salvar no celular
     *  enquanto o envio roda nao perde a alteracao nova */
    private val travaArquivos = Any()
    private inline fun <T> naFila(bloco: () -> T): T = synchronized(travaArquivos, bloco)
    val escopo = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private const val PREFIXO_LOCAL = "local-"

    fun iniciar(ctx: Context, empresa: String) {
        base = File(ctx.filesDir, "offline/" + empresa.ifEmpty { "_" }).also { it.mkdirs() }
        atualizarEstado()
    }

    private fun pasta(nome: String) = File(base ?: error("Repo não iniciado"), nome).also { it.mkdirs() }
    private fun ler(f: File): JSONObject? = try { if (f.exists()) JSONObject(f.readText()) else null } catch (e: Exception) { null }
    private fun lerTexto(f: File): String? = try { if (f.exists()) f.readText() else null } catch (e: Exception) { null }
    private fun gravar(f: File, j: Any) {
        val tmp = File(f.parentFile, f.name + ".tmp")
        tmp.writeText(j.toString()); tmp.renameTo(f).let { if (!it) { f.delete(); tmp.renameTo(f) } }
    }
    private fun arqCache(cid: String, did: String) = File(pasta("cache"), "${cid}__${did}.json")
    private fun arqLista(cid: String) = File(pasta("cache"), "lista_${cid}.json")
    private fun arqTracados(cid: String) = File(pasta("cache"), "tracados_${cid}.json")
    private fun arqCidades() = File(pasta("cache"), "cidades.json")
    private fun arqFila(cid: String, did: String) = File(pasta("fila"), "${cid}__${did}.json")
    private fun arqRenomeados() = File(pasta("cache"), "renomeados.json")
    /** M1.5: exclusoes feitas sem internet */
    private fun arqExcluir(cid: String, did: String) = File(pasta("fila_excluir"), "${cid}__${did}.json")
    private fun excluidosDa(cid: String): Set<String> = pasta("fila_excluir").listFiles().orEmpty()
        .mapNotNull { ler(it) }.filter { it.optString("cidade") == cid }.map { it.optString("diagrama") }.toSet()
    /** cidades criadas sem internet (M0.9): enviadas antes dos locais delas */
    private fun pastaCidadesNovas() = pasta("fila_cidades")
    private const val PREFIXO_CIDADE = "local-cidade-"
    private fun cidadeLocal(cid: String) = cid.startsWith(PREFIXO_CIDADE)
    private fun semAcento(t: String) = java.text.Normalizer.normalize(t.trim().lowercase(), java.text.Normalizer.Form.NFD)
        .replace(Regex("\\p{Mn}+"), "")

    /** id local (criado sem internet) que ja ganhou id do servidor */
    private fun resolver(did: String): String = ler(arqRenomeados())?.optString(did)?.ifEmpty { null } ?: did
    /** M1.6: o mapa inteiro lido uma vez (pra resolver varios ids) */
    private fun renomeados(): Map<String, String> {
        val j = ler(arqRenomeados()) ?: return emptyMap()
        return j.keys().asSequence().associateWith { j.optString(it) }.filterValues { it.isNotEmpty() }
    }

    private fun online() { if (EstadoOffline.semConexao) { EstadoOffline.semConexao = false; enviarDepois() } }
    private fun offline(quando: Long) { EstadoOffline.semConexao = true; if (quando > 0) EstadoOffline.baixadoEm = quando }

    fun textoBaixado(): String =
        if (EstadoOffline.baixadoEm <= 0) "" else SimpleDateFormat("dd/MM HH:mm", Locale("pt", "BR")).format(Date(EstadoOffline.baixadoEm))

    // ---------------- leitura ----------------
    suspend fun cidades(): List<Cidade> = withContext(Dispatchers.IO) { cidadesIO() }

    private suspend fun cidadesIO(): List<Cidade> {
        val lista = try {
            Api.cidadesJson().also { gravar(arqCidades(), JSONObject().put("lista", it).put("quando", System.currentTimeMillis())); online() }
        } catch (e: ErroServidor) {
            if (!e.semConexao) throw e
            val c = ler(arqCidades()) ?: if (pastaCidadesNovas().listFiles().orEmpty().isNotEmpty())
                JSONObject().put("lista", JSONArray()) else throw e
            offline(c.optLong("quando")); c.getJSONArray("lista")
        }
        val r = (0 until lista.length()).map { Api.cidadeDeJson(lista.getJSONObject(it)) }.toMutableList()
        for (f in pastaCidadesNovas().listFiles().orEmpty().sortedBy { it.name }) {
            val c = ler(f) ?: continue
            val id = c.optString("id")
            if (id.isEmpty()) continue
            r += Cidade(id, c.optString("nome"), c.optString("uf"), c.optString("titulo"), pendentesDa(id).size,
                        categoriaDe(c.optString("categoria")))
        }
        return r
    }

    /** sem internet: a cidade fica no celular e ja pode receber locais; sobe quando a rede voltar */
    suspend fun criarCidade(nome: String, uf: String, categoria: String = CATEGORIA_CIDADE): Cidade =
        withContext(Dispatchers.IO) { criarCidadeIO(nome, uf, categoria) }

    private suspend fun criarCidadeIO(nome: String, uf: String, categoria: String): Cidade {
        try {
            return Api.criarCidade(nome, uf, categoria).also { online() }
        } catch (e: ErroServidor) { if (!e.semConexao) throw e }
        val id = PREFIXO_CIDADE + System.currentTimeMillis()
        val u = if (categoria == CATEGORIA_BACKBONE) "" else uf.trim().uppercase()
        val titulo = if (u.isEmpty()) nome.trim() else "${nome.trim()} - $u"
        naFila {
            gravar(File(pastaCidadesNovas(), "$id.json"), JSONObject().put("id", id).put("nome", nome.trim())
                .put("uf", u).put("titulo", titulo).put("categoria", categoria)
                .put("quando", System.currentTimeMillis()).put("erro", ""))
        }
        atualizarEstado(); offline(0)
        return Cidade(id, nome.trim(), u, titulo, 0, categoria)
    }

    suspend fun diagramas(cid0: String): List<ItemDiagrama> = withContext(Dispatchers.IO) { diagramasIO(cid0) }

    private suspend fun diagramasIO(cid0: String): List<ItemDiagrama> {
        val cid = resolver(cid0)
        val lista = if (cidadeLocal(cid)) JSONArray() else try {
            Api.diagramasJson(cid).also {
                gravar(arqLista(cid), JSONObject().put("lista", it).put("quando", System.currentTimeMillis()))
                online()
                baixarCidade(cid, it)
            }
        } catch (e: ErroServidor) {
            if (!e.semConexao) throw e
            val c = ler(arqLista(cid)) ?: if (pendentesDa(cid).isNotEmpty()) JSONObject().put("lista", JSONArray()) else { offline(0); throw ErroServidor(
                "Sem internet, e esta cidade ainda não foi aberta com internet neste celular. " +
                "O mapa de ruas funciona; os locais aparecem depois de abrir a cidade uma vez com internet.",
                semConexao = true) }
            offline(c.optLong("quando")); c.optJSONArray("lista") ?: JSONArray()
        }
        // o que esta na fila deste celular vale mais (e os criados sem internet aparecem)
        val itens = LinkedHashMap<String, JSONObject>()
        for (i in 0 until lista.length()) lista.optJSONObject(i)?.let { j -> j.optString("id").takeIf { it.isNotEmpty() }?.let { itens[it] = j } }
        for (f in pasta("fila").listFiles().orEmpty()) {
            val p = ler(f) ?: continue
            if (p.optString("cidade") != cid) continue
            val did = p.optString("diagrama")
            if (did.isEmpty()) continue
            val conteudo = p.optJSONObject("conteudo") ?: continue
            val antigo = itens[did]
            val novo = resumo(did, conteudo).put("_pendente", true)
                .put("imagens", antigo?.optJSONArray("imagens") ?: JSONArray())
            // a observacao do servidor (arquivo ao lado) vale mais que a de dentro do diagrama
            if (antigo != null && antigo.has("observacao"))
                for (k in listOf("observacao", "observacao_por", "observacao_em")) novo.put(k, antigo.optString(k))
            itens[did] = novo
        }
        for (d in excluidosDa(cid)) itens.remove(d)        // M1.5: excluido aqui, ainda nao enviado
        // M1.6: a fila de fotos (e os ids renomeados) e lida UMA vez, nao uma vez por local
        val ops = opsDeFotos()
        for ((did, j) in itens) {
            val antes = InfoImagem.lista(j.optJSONArray("imagens"))
            val depois = comFotosPendentes(cid, did, antes, ops)
            if (depois != antes) j.put("imagens", JSONArray(depois.map { it.json() }))
            obsPendente(cid, did, ops)?.let {
                j.put("observacao", it).put("observacao_por", "").put("observacao_em", "aguardando envio")
            }
        }
        return itens.values.map { Api.itemDe(it) }
    }

    /** M0.38: tracados da cidade (linhas do KML). Sem internet: os guardados. */
    suspend fun tracados(cid0: String): List<Tracado> = withContext(Dispatchers.IO) {
        val cid = resolver(cid0)
        if (cidadeLocal(cid)) return@withContext emptyList()
        try {
            val a = Api.tracadosJson(cid)
            gravar(arqTracados(cid), JSONObject().put("tracados", a))
            Tracado.lista(a)
        } catch (e: ErroServidor) {
            if (e.status == 404) emptyList()                    // servidor antigo
            else Tracado.lista(ler(arqTracados(cid))?.optJSONArray("tracados"))
        }
    }

    /** so com internet. Devolve quantos entraram */
    suspend fun adicionarTracados(cid0: String, lista: JSONArray): Int = withContext(Dispatchers.IO) {
        val cid = resolver(cid0)
        if (cidadeLocal(cid)) throw ErroServidor("A cidade ainda não subiu para o servidor.", semConexao = true)
        val r = Api.adicionarTracados(cid, lista)
        gravar(arqTracados(cid), JSONObject().put("tracados", r.optJSONArray("tracados") ?: JSONArray()))
        r.optJSONArray("adicionados")?.length() ?: 0
    }

    /** M0.39: novo desenho do tracado (so com internet). Devolve a lista nova */
    suspend fun alterarTracado(cid0: String, tid: String, pontos: List<Pair<Double, Double>>): List<Tracado> =
        withContext(Dispatchers.IO) {
            val cid = resolver(cid0)
            if (cidadeLocal(cid)) throw ErroServidor("A cidade ainda não subiu para o servidor.", semConexao = true)
            val r = Api.alterarTracado(cid, tid, JSONObject().put("pontos", Enlaces.rotaJson(pontos)))
            val a: JSONArray = r.optJSONArray("tracados") ?: JSONArray()
            gravar(arqTracados(cid), JSONObject().put("tracados", a))
            Tracado.lista(a)
        }

    /** com internet: deixa todos os diagramas da cidade guardados (so os que mudaram) */
    private fun baixarCidade(cid: String, lista: JSONArray) {
        escopo.launch {
            for (i in 0 until lista.length()) {
                val it0 = lista.optJSONObject(i) ?: continue
                val did = it0.optString("id")
                if (did.isEmpty()) continue
                val guardado = ler(arqCache(cid, did))
                if (guardado?.optString("versao") == it0.optString("versao")) continue
                try {
                    val d = Api.abrir(cid, did)
                    gravar(arqCache(cid, did), JSONObject().put("conteudo", d.conteudo).put("versao", d.versao)
                        .put("quando", System.currentTimeMillis()))
                } catch (e: ErroServidor) { if (e.semConexao) return@launch }
            }
        }
    }

    suspend fun abrir(cid0: String, did0: String): Diagrama = withContext(Dispatchers.IO) { abrirIO(cid0, did0) }

    private suspend fun abrirIO(cid0: String, did0: String): Diagrama {
        val cid = resolver(cid0)
        val did = resolver(did0)
        ler(arqFila(cid, did))?.let { p ->       // alterado aqui e nao enviado: vale o daqui
            p.optJSONObject("conteudo")?.let { return Diagrama(did, it, p.optString("versao_base")) }
        }
        return try {
            Api.abrir(cid, did).also {
                gravar(arqCache(cid, did), JSONObject().put("conteudo", it.conteudo).put("versao", it.versao)
                    .put("quando", System.currentTimeMillis()))
                online()
            }
        } catch (e: ErroServidor) {
            if (!e.semConexao) throw e
            val c = ler(arqCache(cid, did))?.takeIf { it.optJSONObject("conteudo") != null } ?: throw ErroServidor(
                "Sem internet, e este local ainda não foi baixado neste celular.", semConexao = true)
            offline(c.optLong("quando"))
            Diagrama(did, c.getJSONObject("conteudo"), c.optString("versao"))
        }
    }

    // ---------------- escrita ----------------
    suspend fun criarDiagrama(cid0: String, nome: String, conteudo: JSONObject): Diagrama = withContext(Dispatchers.IO) {
        val cid = resolver(cid0)
        // M1.6: o id local nasce antes do pedido e vai como "id_cliente": se a resposta se
        // perder (timeout) e o pedido for repetido pela fila, o servidor nao duplica o local
        val did = PREFIXO_LOCAL + System.currentTimeMillis()
        if (cidadeLocal(cid)) {         // a cidade ainda nem existe no servidor
            enfileirar(cid, did, conteudo, "", criar = true, nome = nome)
            return@withContext Diagrama(did, conteudo, "")
        }
        try {
            Api.criarDiagrama(cid, nome, conteudo, idCliente = did).also {
                gravar(arqCache(cid, it.id), JSONObject().put("conteudo", conteudo).put("versao", it.versao)
                    .put("quando", System.currentTimeMillis()))
                online()
            }
        } catch (e: ErroServidor) {
            if (!e.semConexao) throw e
            enfileirar(cid, did, conteudo, "", criar = true, nome = nome)
            offline(0)
            Diagrama(did, conteudo, "")
        }
    }

    suspend fun salvar(cid0: String, did0: String, conteudo: JSONObject, versaoBase: String,
                       forcar: Boolean = false): Salvo = withContext(Dispatchers.IO) {
        salvarIO(cid0, did0, conteudo, versaoBase, forcar)
    }

    private suspend fun salvarIO(cid0: String, did0: String, conteudo: JSONObject, versaoBase: String,
                                 forcar: Boolean): Salvo {
        val cid = resolver(cid0)
        // M1.6: ler a fila e regravar e uma coisa so (o envio pode estar trocando o id agora)
        val (did, fila) = naFila {
            val did = resolver(did0)
            val fila = ler(arqFila(cid, did))
            if (fila?.optBoolean("criar") == true) {
                // ainda nem chegou no servidor: so atualiza o que vai ser criado
                enfileirar(cid, did, conteudo, "", criar = true, nome = fila.optString("nome"),
                           idCliente = fila.optString("id_cliente"))
            }
            did to fila
        }
        if (fila?.optBoolean("criar") == true) { enviarDepois(); return Salvo("", false) }
        // id local que ja foi criado no servidor: a versao e a da copia guardada
        val vb = if (versaoBase.isEmpty() && did != did0) ler(arqCache(cid, did))?.optString("versao").orEmpty() else versaoBase
        return try {
            val v = Api.salvar(cid, did, conteudo, vb, forcar)
            gravar(arqCache(cid, did), JSONObject().put("conteudo", conteudo).put("versao", v)
                .put("quando", System.currentTimeMillis()))
            naFila { arqFila(cid, did).delete() }
            atualizarEstado(); online()
            Salvo(v, true)
        } catch (e: ErroServidor) {
            if (!e.semConexao) throw e
            naFila {
                // a base e a da alteracao mais antiga ainda nao enviada (se houver)
                val base = ler(arqFila(cid, did))?.optString("versao_base") ?: fila?.optString("versao_base") ?: vb
                enfileirar(cid, did, conteudo, base, criar = false, nome = "")
            }
            offline(0)
            Salvo(vb, false)
        }
    }

    /** M1.5: exclui um local (no servidor ele vai pra lixeira). Sem internet: fica na fila e some
     *  do mapa deste celular ja. Devolve se ja chegou ao servidor.
     *  M1.6: versaoBase = a versao que este celular conhecia (o servidor recusa com 409 se o local
     *  mudou depois); soltos = os presos neste poste que foram soltos antes (sem internet, o poste
     *  so e excluido depois que eles subirem). */
    suspend fun excluirDiagrama(cid0: String, did0: String, titulo: String, versaoBase: String = "",
                                soltos: List<String> = emptyList()): Boolean = withContext(Dispatchers.IO) {
        val cid = resolver(cid0)
        val did = resolver(did0)
        fun limpar() { naFila { arqFila(cid, did).delete() }; arqCache(cid, did).delete(); tirarDaLista(cid, did); atualizarEstado() }
        val fila = ler(arqFila(cid, did))
        // criado sem internet e ainda nao enviado: basta esquecer
        if (cidadeLocal(cid) || fila?.optBoolean("criar") == true) { limpar(); return@withContext true }
        // alterado aqui sem enviar: a base e a da fila (a lista mostra esse sem versao)
        val vb = fila?.optString("versao_base")?.ifEmpty { null } ?: versaoBase.ifEmpty { null }
                 ?: ler(arqCache(cid, did))?.optString("versao").orEmpty()
        try {
            Api.excluirDiagrama(cid, did, vb)
            limpar(); online(); true
        } catch (e: ErroServidor) {
            when {
                e.status == 404 -> { limpar(); true }        // ja tinha sido excluido
                e.semConexao -> {
                    naFila {
                        arqFila(cid, did).delete()           // alteracao que ia subir perde o sentido
                        gravar(arqExcluir(cid, did), JSONObject().put("cidade", cid).put("diagrama", did)
                            .put("titulo", titulo).put("quando", System.currentTimeMillis()).put("erro", "")
                            .put("conflito", "").put("versao_base", vb).put("soltar", JSONArray(soltos)))
                    }
                    atualizarEstado(); offline(0); false
                }
                else -> throw e
            }
        }
    }

    private fun tirarDaLista(cid: String, did: String) {
        val c = ler(arqLista(cid)) ?: return
        val l = c.optJSONArray("lista") ?: return
        val nova = JSONArray()
        for (i in 0 until l.length()) l.optJSONObject(i)?.let { if (it.optString("id") != did) nova.put(it) }
        gravar(arqLista(cid), c.put("lista", nova))
    }

    private fun enfileirar(cid: String, did: String, conteudo: JSONObject, versaoBase: String,
                           criar: Boolean, nome: String, idCliente: String = "") {
        naFila {
            gravar(arqFila(cid, did), JSONObject().put("cidade", cid).put("diagrama", did)
                .put("conteudo", conteudo).put("versao_base", versaoBase).put("criar", criar)
                .put("nome", nome).put("quando", System.currentTimeMillis()).put("conflito", "").put("erro", "")
                .also { if (idCliente.isNotEmpty()) it.put("id_cliente", idCliente) })
        }
        atualizarEstado()
    }

    // ---------------- imagens dos equipamentos (M0.35) ----------------
    private fun pastaImagens() = pasta("imagens")
    private fun pastaImagensEnviar() = pasta("imagens_enviar")

    /** guarda no celular e sobe; sem internet fica na fila (o id ja vale). Devolve o id. */
    suspend fun guardarImagem(bytes: ByteArray): String {
        val id = Imagens.idDe(bytes) ?: throw ErroServidor("Só imagens JPG ou PNG.", 400)
        withContext(Dispatchers.IO) {
            val f = File(pastaImagens(), id)
            if (!f.exists()) File(pastaImagens(), "$id.tmp").also { it.writeBytes(bytes) }.renameTo(f)
        }
        try {
            Api.enviarImagem(bytes)
            online()
        } catch (e: ErroServidor) {
            if (!(e.semConexao || e.status == 401)) throw e
            withContext(Dispatchers.IO) { File(pastaImagensEnviar(), id).writeBytes(ByteArray(0)) }
            if (e.semConexao) offline(0)
        }
        return id
    }

    /** bytes da imagem: a copia do celular ou baixada (e guardada - a imagem nunca muda) */
    suspend fun imagem(id: String): ByteArray {
        if (!Imagens.idValido(id)) throw ErroServidor("Imagem inválida.", 404)
        val f = File(pastaImagens(), id)
        if (withContext(Dispatchers.IO) { f.exists() }) return withContext(Dispatchers.IO) { f.readBytes() }
        val b = Api.baixarImagem(id)
        if (Imagens.idDe(b) == id) withContext(Dispatchers.IO) {
            File(pastaImagens(), "$id.tmp").also { it.writeBytes(b) }.renameTo(f)
        }
        return b
    }

    fun imagensPendentes() = if (base == null) 0 else pastaImagensEnviar().listFiles().orEmpty().size

    /** M1.6: recusa definitiva (a imagem em si nao serve): a marca pode ir embora */
    private fun imagemInvalida(status: Int) = status == 400 || status == 415 || status == 422

    /** sobe as fotos tiradas sem internet. false se ainda faltou alguma (sem rede / sessao).
     *  M1.6: a marca guarda o motivo quando o servidor recusa por outro motivo (ex.: 413 grande
     *  demais): a foto NAO e jogada fora (o diagrama aponta pra ela) e a faixa avisa. */
    private suspend fun enviarImagensPendentes(): Boolean {
        for (marca in pastaImagensEnviar().listFiles().orEmpty()) {
            if (marca.length() > 0L) continue                 // recusada antes: espera a pessoa decidir
            val arq = File(pastaImagens(), marca.name)
            if (!arq.exists()) { marca.delete(); continue }
            try {
                Api.enviarImagem(arq.readBytes())
                marca.delete()
            } catch (e: ErroServidor) {
                when {
                    e.semConexao || e.status == 401 -> return false
                    imagemInvalida(e.status) -> marca.delete()
                    else -> marca.writeText(e.message?.ifBlank { null } ?: "recusada (${e.status})")
                }
            }
        }
        return true
    }

    /** M1.6: fotos recusadas: tentar de novo (true) ou desistir delas (false) */
    fun fotosRecusadas(tentarDeNovo: Boolean) {
        escopo.launch {
            if (base == null) return@launch
            for (marca in pastaImagensEnviar().listFiles().orEmpty()) {
                if (marca.length() == 0L) continue
                if (tentarDeNovo) marca.writeBytes(ByteArray(0)) else marca.delete()
            }
            atualizarEstado()
            if (tentarDeNovo) enviarPendentes()
        }
    }

    // ---------------- fotos do local (M0.36) ----------------
    // Cada foto anexada/removida pelo mapa e uma operacao: com internet vai direto;
    // sem internet fica em fila_fotos e a lista ja mostra (sobe quando a rede voltar).
    private fun pastaFilaFotos() = pasta("fila_fotos")

    /** uma operacao da fila de fotos, com cidade/diagrama ja resolvidos (ids do servidor) */
    private class OpFoto(val arq: File, val j: JSONObject, val cid: String, val did: String)

    /** M1.6: le a fila (e os renomeados) uma vez so */
    private fun opsDeFotos(): List<OpFoto> {
        val ren = renomeados()
        return pastaFilaFotos().listFiles().orEmpty().filter { it.name.endsWith(".json") }
            .mapNotNull { f -> ler(f)?.let { j ->
                val c = j.optString("cidade"); val d = j.optString("diagrama")
                OpFoto(f, j, ren[c] ?: c, ren[d] ?: d)
            } }
            .sortedBy { it.j.optLong("quando") }
    }

    private fun comFotosPendentes(cid: String, did: String, lista: List<InfoImagem>, ops: List<OpFoto>): List<InfoImagem> {
        var r = lista
        for (o in ops) {
            if (o.cid != cid || o.did != did) continue
            val op = o.j
            r = if (op.optString("op") == "remover") r.filter { it.id != op.optString("id") }
                else if (op.optString("op") == "observacao") r
                else InfoImagem.lista(JSONArray().put(op.optJSONObject("imagem") ?: JSONObject())).firstOrNull()
                         ?.let { img -> if (r.any { it.id == img.id }) r else r + img } ?: r
        }
        return r
    }

    /** anexa (img) ou remove (idRemover) uma foto do local. Devolve a lista nova e se ja foi ao servidor. */
    suspend fun fotoDoLocal(cid0: String, did0: String, atuais: List<InfoImagem>,
                            img: InfoImagem? = null, idRemover: String = ""): Pair<List<InfoImagem>, Boolean> =
        withContext(Dispatchers.IO) {
            val cid = resolver(cid0); val did = resolver(did0)
            // fila do mesmo local ainda nao enviada: entra atras dela (a ordem importa)
            val local = cidadeLocal(cid) || did.startsWith(PREFIXO_LOCAL) || opsDeFotos().any { it.cid == cid && it.did == did }
            if (!local) try {
                val lista = if (img != null) Api.anexarFotoLocal(cid, did, img) else Api.removerFotoLocal(cid, did, idRemover)
                online()
                return@withContext lista to true
            } catch (e: ErroServidor) {
                if (!e.semConexao) throw e
                offline(0)
            }
            val quando = System.currentTimeMillis()
            val op = JSONObject().put("cidade", cid).put("diagrama", did).put("quando", quando)
            if (img != null) op.put("op", "anexar").put("imagem", img.json()) else op.put("op", "remover").put("id", idRemover)
            gravar(File(pastaFilaFotos(), "$quando-${(1000..9999).random()}.json"), op)
            val nova = if (img != null) (if (atuais.any { it.id == img.id }) atuais else atuais + img)
                       else atuais.filter { it.id != idRemover }
            enviarDepois()
            nova to false
        }

    private fun obsPendente(cid: String, did: String, ops: List<OpFoto>): String? =
        ops.lastOrNull { it.j.optString("op") == "observacao" && it.cid == cid && it.did == did }?.j?.optString("texto")

    /** M0.37: grava a observacao do item. Sem internet fica na mesma fila das fotos.
     *  Devolve (texto, por, quando) e se ja foi ao servidor. */
    suspend fun observacaoDoLocal(cid0: String, did0: String, texto: String): Pair<List<String>, Boolean> =
        withContext(Dispatchers.IO) {
            val cid = resolver(cid0); val did = resolver(did0)
            val local = cidadeLocal(cid) || did.startsWith(PREFIXO_LOCAL) || opsDeFotos().any { it.cid == cid && it.did == did }
            if (!local) try {
                val r = Api.observacaoLocal(cid, did, texto)
                online()
                return@withContext listOf(r.optString("observacao"), r.optString("observacao_por"), r.optString("observacao_em")) to true
            } catch (e: ErroServidor) {
                if (!e.semConexao) throw e
                offline(0)
            }
            val quando = System.currentTimeMillis()
            gravar(File(pastaFilaFotos(), "$quando-${(1000..9999).random()}.json"),
                   JSONObject().put("cidade", cid).put("diagrama", did).put("quando", quando)
                       .put("op", "observacao").put("texto", texto))
            enviarDepois()
            listOf(texto.trim(), "", "aguardando envio") to false
        }

    /** M1.6: so conta os arquivos (sem ler cada um) */
    fun fotosPendentes() = if (base == null) 0 else pastaFilaFotos().listFiles().orEmpty().count { it.name.endsWith(".json") }

    /** manda as fotos anexadas/removidas sem internet. false se parou por falta de rede */
    private suspend fun enviarFotosDosLocais(): Boolean {
        for (o in opsDeFotos()) {
            val f = o.arq; val op = o.j; val cid = o.cid; val did = o.did
            if (cidadeLocal(cid) || did.startsWith(PREFIXO_LOCAL)) continue      // o local ainda nao subiu
            try {
                if (op.optString("op") == "observacao") Api.observacaoLocal(cid, did, op.optString("texto"))
                else if (op.optString("op") == "remover") Api.removerFotoLocal(cid, did, op.optString("id"))
                else InfoImagem.lista(JSONArray().put(op.optJSONObject("imagem") ?: JSONObject())).firstOrNull()
                         ?.let { Api.anexarFotoLocal(cid, did, it) }
                f.delete()
            } catch (e: ErroServidor) {
                when {
                    e.semConexao -> { withContext(Dispatchers.Main) { EstadoOffline.semConexao = true }; return false }
                    e.status == 401 -> return false
                    else -> f.delete()          // local apagado / foto recusada: nao tem o que fazer
                }
            }
        }
        return true
    }

    // ---------------- fila ----------------
    fun pendentesDa(cid: String) = EstadoOffline.pendentes.filter { it.cidade == cid }

    fun atualizarEstado() {
        if (base == null) return
        EstadoOffline.pendentes = pasta("fila").listFiles().orEmpty().mapNotNull { f ->
            val p = ler(f) ?: return@mapNotNull null
            Pendente(p.optString("cidade"), p.optString("diagrama"),
                     p.optJSONObject("conteudo")?.optJSONObject("local")?.optString("nome")?.ifEmpty { null }
                         ?: p.optString("nome").ifEmpty { p.optString("diagrama") },
                     p.optBoolean("criar"), p.optString("conflito"), p.optString("erro"), p.optLong("quando"),
                     apagado = p.optBoolean("apagado"))
        }.plus(pastaCidadesNovas().listFiles().orEmpty().mapNotNull { f ->
            val c = ler(f) ?: return@mapNotNull null
            Pendente(c.optString("id"), "", "Cidade " + c.optString("titulo"), true, "", c.optString("erro"), c.optLong("quando"))
        }).plus(pasta("fila_excluir").listFiles().orEmpty().mapNotNull { f ->
            val e = ler(f) ?: return@mapNotNull null
            Pendente(e.optString("cidade"), e.optString("diagrama"), "Excluir " + e.optString("titulo"), false,
                     e.optString("conflito"), e.optString("erro"), e.optLong("quando"), excluir = true)
        }).sortedBy { it.quando }
        // M1.6: fotos recusadas pelo servidor (a marca guarda o motivo)
        val recusadas = pastaImagensEnviar().listFiles().orEmpty().filter { it.length() > 0L }
        EstadoOffline.fotosRecusadas = if (recusadas.isEmpty()) "" else
            "${quantos(recusadas.size, "foto recusada", "fotos recusadas")} pelo servidor (" +
                (try { recusadas[0].readText().take(120) } catch (e: Exception) { "erro" }) + ")"
    }

    fun enviarDepois() { escopo.launch { enviarPendentes() } }

    /** M0.19: a rede do celular voltou. Se a faixa "Sem internet" esta na tela, confere se o
     *  servidor responde (algumas tentativas, a rede leva uns segundos pra firmar) e tira a faixa
     *  sozinha, sem precisar tocar em Atualizar. Sem servidor, a faixa continua. */
    fun aoVoltarRede() {
        if (!EstadoOffline.semConexao) { enviarDepois(); return }
        if (base == null || Api.token == null) return
        escopo.launch {
            for (espera in longArrayOf(0L, 2000L, 5000L, 10000L)) {
                if (espera > 0) delay(espera)
                if (!EstadoOffline.semConexao) return@launch
                val respondeu = try { Api.cidadesJson(); true } catch (e: ErroServidor) { !e.semConexao } catch (e: Exception) { false }
                if (respondeu) {
                    withContext(Dispatchers.Main) { online(); EstadoOffline.rodada++ }
                    return@launch
                }
            }
        }
    }

    /** M1.6: apaga o arquivo da fila so se ninguem mexeu nele desde que foi lido pra envio.
     *  Se mudou (salvo de novo enquanto subia), a alteracao nova fica, com a base atualizada. */
    private fun terminarEnvio(f: File, lido: String, aoMudar: (JSONObject) -> Unit) = naFila {
        val agora = lerTexto(f) ?: return@naFila
        if (agora == lido) f.delete()
        else try { aoMudar(JSONObject(agora)) } catch (e: Exception) { f.delete() }
    }

    /** M1.6: marca conflito/erro so se o arquivo ainda e o que foi enviado (senao a alteracao
     *  nova tenta na proxima rodada) */
    private fun marcarSeIgual(f: File, lido: String, p: JSONObject) = naFila {
        if (lerTexto(f) == lido) gravar(f, p)
    }

    /** manda a fila pro servidor. Devolve quantos foram. */
    suspend fun enviarPendentes(): Int = trava.withLock {
        if (base == null || Api.token == null) return 0
        var enviados = 0
        var deNovo = false
        withContext(Dispatchers.Main) { EstadoOffline.enviando = true }
        try {
            // M0.35: as fotos sobem antes dos diagramas que apontam pra elas
            if (!enviarImagensPendentes()) return@withLock enviados
            var parar = false
            for (f in pastaCidadesNovas().listFiles().orEmpty().sortedBy { it.name }) {
                val c = ler(f) ?: continue
                if (c.optString("erro").isNotEmpty()) continue
                try {
                    val cat = categoriaDe(c.optString("categoria"))
                    val nova = try { Api.criarCidade(c.optString("nome"), c.optString("uf"), cat) } catch (e: ErroServidor) {
                        if (e.status != 409) throw e
                        // alguem criou a mesma cidade nesse meio tempo: usa a de la (nao duplica)
                        Api.cidades().firstOrNull { it.categoria == cat && semAcento(it.titulo) == semAcento(c.optString("titulo")) } ?: throw e
                    }
                    naFila {
                        f.delete()
                        renomearCidade(c.optString("id"), nova.id)
                    }
                    enviados++
                } catch (e: ErroServidor) {
                    when {
                        e.semConexao -> { withContext(Dispatchers.Main) { EstadoOffline.semConexao = true }; parar = true; break }
                        e.status == 401 -> { parar = true; break }
                        else -> naFila { gravar(f, c.put("erro", e.message ?: "erro")) }
                    }
                }
            }
            if (parar) return@withLock enviados
            // M1.6: postes criados antes do que fica preso neles (Referencias.ordemEnvio)
            val arquivos = pasta("fila").listFiles().orEmpty().mapNotNull { f -> ler(f)?.let { f to it } }
                .sortedWith(compareBy(Referencias.ordemEnvio) { it.second }).map { it.first }
            for (f in arquivos) {
                // M1.6: le de novo agora (um envio anterior desta rodada pode ter trocado ids aqui)
                val (lido, p) = naFila {
                    val t = lerTexto(f) ?: return@naFila null
                    val j = try { JSONObject(t) } catch (e: Exception) { return@naFila null }
                    // garante os ids novos (poste / cabo ligado) antes de mandar
                    val c = j.optJSONObject("conteudo")
                    if (c != null && Referencias.trocar(c, renomeados())) { gravar(f, j); j.toString() to j } else t to j
                } ?: continue
                if (p.optString("conflito").isNotEmpty() || p.optString("erro").isNotEmpty()) continue
                val cid = p.optString("cidade"); val did = p.optString("diagrama")
                if (cid.isEmpty() || did.isEmpty()) continue
                if (cidadeLocal(cid)) continue          // a cidade dele ainda nao subiu
                val conteudo = p.optJSONObject("conteudo") ?: continue
                // M1.6: preso num poste que ainda nao subiu (ex.: a criacao dele deu erro): espera
                val posteLocal = Referencias.posteLocal(conteudo, PREFIXO_LOCAL)
                if (posteLocal.isNotEmpty() && pasta("fila").listFiles().orEmpty().any {
                        it.name.endsWith("__$posteLocal.json") }) continue
                try {
                    if (p.optBoolean("criar")) {
                        val nome = conteudo.optJSONObject("local")?.optString("nome")?.ifEmpty { null } ?: p.optString("nome")
                        // M1.6: id_cliente = o id local (ou o guardado ao "Recriar"): repetir nao duplica
                        val idCliente = p.optString("id_cliente").ifEmpty { did }
                        val (d, repetido) = Api.criarDiagramaR(cid, nome, conteudo, idCliente)
                        gravar(arqCache(cid, d.id), JSONObject().put("conteudo", conteudo).put("versao", d.versao)
                            .put("quando", System.currentTimeMillis()))
                        naFila {
                            val agora = lerTexto(f)
                            if (agora != null && (agora != lido || repetido)) {
                                // salvo de novo enquanto subia, ou o servidor ja tinha este (criado
                                // num envio que perdeu a resposta, talvez com conteudo mais velho):
                                // vira uma alteracao normal do local criado
                                val j = try { JSONObject(agora) } catch (e: Exception) { null }
                                if (j != null) {
                                    j.put("criar", false).put("diagrama", d.id).put("versao_base", d.versao).remove("id_cliente")
                                    gravar(arqFila(cid, d.id), j)
                                    deNovo = true
                                }
                            }
                            f.delete()
                            if (did != d.id) { arqCache(cid, did).delete(); renomear(did, d.id) }
                        }
                    } else {
                        val v = Api.salvar(cid, did, conteudo, p.optString("versao_base"), p.optBoolean("forcar"))
                        gravar(arqCache(cid, did), JSONObject().put("conteudo", conteudo).put("versao", v)
                            .put("quando", System.currentTimeMillis()))
                        terminarEnvio(f, lido) { j ->
                            j.remove("forcar")
                            gravar(f, j.put("versao_base", v)); deNovo = true
                        }
                    }
                    enviados++
                    withContext(Dispatchers.Main) { EstadoOffline.semConexao = false }
                } catch (e: ErroServidor) {
                    when {
                        e.semConexao -> { withContext(Dispatchers.Main) { EstadoOffline.semConexao = true }; parar = true; break }
                        e.status == 401 -> { parar = true; break }
                        e.status == 409 -> marcarSeIgual(f, lido, p.put("conflito",
                            e.extra?.optString("alterado_por").orEmpty().ifEmpty { "Outra pessoa" }))
                        // M1.6: excluido no servidor (ex.: no PC): a pessoa escolhe Recriar ou Descartar
                        e.status == 404 && !p.optBoolean("criar") -> marcarSeIgual(f, lido,
                            p.put("erro", "este local foi excluído no servidor").put("apagado", true))
                        else -> marcarSeIgual(f, lido, p.put("erro", e.message ?: "erro"))
                    }
                }
            }
            // M1.6: sem rede no meio: as exclusoes esperam (o poste so sai depois dos presos soltos)
            if (parar) return@withLock enviados
            // M1.5: exclusoes (depois das alteracoes: ex. soltar os presos num poste antes de excluir o poste)
            for (f in pasta("fila_excluir").listFiles().orEmpty().sortedBy { it.name }) {
                val e0 = ler(f) ?: continue
                if (e0.optString("erro").isNotEmpty() || e0.optString("conflito").isNotEmpty()) continue
                val cid = e0.optString("cidade"); val did = e0.optString("diagrama")
                // M1.6: preso que nao conseguiu ser solto (conflito/erro na fila): o poste fica
                val soltar = e0.optJSONArray("soltar")
                val presos = (0 until (soltar?.length() ?: 0)).map { soltar!!.optString(it) }
                    .filter { it.isNotEmpty() && arqFila(cid, resolver(it)).exists() }
                // so e erro se algum preso travou (erro/conflito); senao ainda esta na vez dele: espera
                val travados = presos.filter { ler(arqFila(cid, resolver(it)))?.let { q ->
                    q.optString("erro").isNotEmpty() || q.optString("conflito").isNotEmpty() } == true }
                if (presos.isNotEmpty() && travados.isEmpty()) continue
                if (travados.isNotEmpty()) {
                    naFila { gravar(f, e0.put("erro", "${quantos(travados.size, "equipamento preso", "equipamentos presos")} " +
                        "nele ainda não foi solto; resolva antes e toque em Tentar de novo")) }
                    continue
                }
                val vb = if (e0.optBoolean("forcar")) "" else e0.optString("versao_base")
                try {
                    try { Api.excluirDiagrama(cid, did, vb) } catch (e: ErroServidor) { if (e.status != 404) throw e }
                    naFila { f.delete() }; arqCache(cid, did).delete(); tirarDaLista(cid, did)
                    enviados++
                    withContext(Dispatchers.Main) { EstadoOffline.semConexao = false }
                } catch (e: ErroServidor) {
                    when {
                        e.semConexao -> { withContext(Dispatchers.Main) { EstadoOffline.semConexao = true }; break }
                        e.status == 401 -> break
                        // M1.6 (servidor B1.9): mudou no servidor desde a versao que este celular viu
                        e.status == 409 -> naFila { gravar(f, e0.put("conflito",
                            e.extra?.optString("alterado_por").orEmpty().ifEmpty { "Outra pessoa" })) }
                        else -> naFila { gravar(f, e0.put("erro", e.message ?: "erro")) }
                    }
                }
            }
            // M0.36: fotos dos locais (depois dos locais criados sem internet ganharem id)
            if (fotosPendentes() > 0 && enviarFotosDosLocais()) enviados++
        } finally {
            withContext(Dispatchers.Main) {
                atualizarEstado(); EstadoOffline.enviando = false
                if (enviados > 0) EstadoOffline.rodada++
            }
        }
        // M1.6: alteracao feita enquanto subia (ou criado repetido): manda o que ficou
        if (deNovo) enviarDepois()
        enviados
    }

    /** a cidade criada sem internet ganhou id no servidor: os locais dela passam a apontar pra ele */
    private fun renomearCidade(antigo: String, novo: String) = naFila {
        gravar(arqRenomeados(), (ler(arqRenomeados()) ?: JSONObject()).put(antigo, novo))
        for (f in pasta("fila").listFiles().orEmpty()) {
            val p = ler(f) ?: continue
            if (p.optString("cidade") != antigo) continue
            p.put("cidade", novo)
            gravar(arqFila(novo, p.optString("diagrama")), p)
            f.delete()
        }
    }

    /** o criado sem internet ganhou id no servidor: troca as referencias (cabos ligados e,
     *  M1.6, o poste de quem esta preso nele) na fila, nas copias e nas listas guardadas */
    private fun renomear(antigo: String, novo: String) = naFila {
        gravar(arqRenomeados(), (ler(arqRenomeados()) ?: JSONObject()).put(antigo, novo))
        val ids = mapOf(antigo to novo)
        for (f in pasta("fila").listFiles().orEmpty().toList() + pasta("cache").listFiles().orEmpty().toList()) {
            if (!f.name.endsWith(".json") || f.name == "renomeados.json" || f.name == "cidades.json" ||
                f.name.startsWith("tracados_")) continue
            val j = ler(f) ?: continue
            if (f.name.startsWith("lista_")) {
                val l = j.optJSONArray("lista") ?: continue
                var mudou = false
                for (i in 0 until l.length()) l.optJSONObject(i)?.let { if (Referencias.trocarNoResumo(it, ids)) mudou = true }
                if (mudou) gravar(f, j)
                continue
            }
            val c = j.optJSONObject("conteudo") ?: continue
            if (Referencias.trocar(c, ids)) gravar(f, j)
        }
        for (f in pasta("fila_excluir").listFiles().orEmpty()) {
            val e = ler(f) ?: continue
            if (e.optString("diagrama") == antigo) { e.put("diagrama", novo); gravar(arqExcluir(e.optString("cidade"), novo), e); f.delete() }
        }
    }

    /** conflito: manter a versao deste celular (manda por cima) */
    fun manterMinha(p: Pendente) {
        escopo.launch {
            naFila {
                when {
                    p.excluir -> {                      // M1.5: exclusao recusada: tenta de novo
                        val fe = arqExcluir(p.cidade, p.diagrama)
                        // M1.6: conflito (mudou no servidor): "Excluir mesmo assim" = sem versao_base
                        ler(fe)?.let { gravar(fe, it.put("erro", "").put("forcar", p.conflito.isNotEmpty() || it.optBoolean("forcar"))
                            .put("conflito", "")) }
                    }
                    p.diagrama.isEmpty() -> {           // cidade recusada: tenta de novo
                        val fc = File(pastaCidadesNovas(), "${p.cidade}.json")
                        ler(fc)?.let { gravar(fc, it.put("erro", "")) }
                    }
                    else -> {
                        val f = arqFila(p.cidade, p.diagrama)
                        ler(f)?.let { gravar(f, it.put("conflito", "").put("erro", "").put("forcar", true)) }
                    }
                }
            }
            atualizarEstado(); enviarPendentes()
        }
    }

    /** M1.6: o local foi excluido no servidor: cria de novo (mesmo nome e conteudo, id novo) */
    fun recriar(p: Pendente) {
        escopo.launch {
            naFila {
                val f = arqFila(p.cidade, p.diagrama)
                ler(f)?.let {
                    // id_cliente proprio desta recriacao: repetir o envio nao cria dois
                    it.remove("forcar")
                    gravar(f, it.put("criar", true).put("apagado", false).put("erro", "").put("conflito", "")
                        .put("versao_base", "").put("nome", p.titulo)
                        .put("id_cliente", PREFIXO_LOCAL + "recriar-" + System.currentTimeMillis()))
                }
            }
            atualizarEstado(); enviarPendentes()
        }
    }

    /** conflito: ficar com a do servidor (descarta o que foi feito aqui) */
    fun usarDoServidor(p: Pendente) {
        escopo.launch {
            naFila {
                when {
                    p.excluir -> arqExcluir(p.cidade, p.diagrama).delete()      // M1.5: desiste de excluir
                    p.diagrama.isEmpty() -> {           // desiste da cidade (e do que foi feito nela)
                        File(pastaCidadesNovas(), "${p.cidade}.json").delete()
                        pasta("fila").listFiles().orEmpty().filter { ler(it)?.optString("cidade") == p.cidade }.forEach { it.delete() }
                    }
                    else -> {
                        arqFila(p.cidade, p.diagrama).delete()
                        arqCache(p.cidade, p.diagrama).delete()
                        if (p.apagado) tirarDaLista(p.cidade, p.diagrama)        // M1.6: "Descartar"
                    }
                }
            }
            withContext(Dispatchers.Main) { atualizarEstado(); EstadoOffline.rodada++ }
        }
    }

    /** resumo (o mesmo do servidor) de um diagrama que so existe/mudou aqui */
    private fun resumo(did: String, c: JSONObject): JSONObject {
        val local = c.optJSONObject("local") ?: JSONObject()
        val r = JSONObject().put("id", did).put("titulo", local.optString("nome").ifEmpty { did })
            .put("tipo", local.optString("tipo")).put("endereco", local.optString("endereco"))
            .put("equipamentos", c.optJSONArray("equipamentos")?.length() ?: 0)
            .put("fusoes", c.optJSONArray("fusoes")?.length() ?: 0).put("alterado_por", "")
            .put("versao", "").put("observacao", local.optString("obs").trim())
            .put("poste", if (local.optString("tipo") in Tipos.noPoste) local.optString("poste") else "")
        if (local.has("lat") && !local.isNull("lat") && local.has("lon") && !local.isNull("lon")) {
            r.put("lat", local.optDouble("lat")).put("lon", local.optDouble("lon"))
        }
        val cabos = JSONArray()
        val eqs = c.optJSONArray("equipamentos") ?: JSONArray()
        for (i in 0 until eqs.length()) {
            val e = eqs.optJSONObject(i) ?: continue
            val enl = e.optJSONObject("enlace") ?: continue
            if (e.optString("tipo") == "CABO" && enl.optString("diagrama").isNotEmpty())
                cabos.put(JSONObject().put("id", e.optString("id")).put("nome", e.optString("nome"))
                    .put("fibras", e.optInt("num_portas")).put("enlace", enl))
        }
        return r.put("cabos", cabos)
    }
}
