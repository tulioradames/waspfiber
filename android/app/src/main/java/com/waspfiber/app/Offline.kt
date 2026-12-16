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
                    val excluir: Boolean = false)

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
}

class Salvo(val versao: String, val enviado: Boolean)

/**
 * Modo offline (M0.8): as telas falam com o Repo, nao direto com a Api.
 *  - com internet: vai ao servidor e guarda uma copia no celular;
 *  - sem internet: le a copia; salvar/criar vai pra uma fila no celular;
 *  - quando a internet volta: envia a fila sozinho. Se alguem salvou o
 *    mesmo diagrama antes (409), vira um conflito pra pessoa decidir.
 * Tudo fica em files/offline/<empresa>/ (cada empresa separada).
 */
object Repo {
    private var base: File? = null
    private val trava = Mutex()
    val escopo = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private const val PREFIXO_LOCAL = "local-"

    fun iniciar(ctx: Context, empresa: String) {
        base = File(ctx.filesDir, "offline/" + empresa.ifEmpty { "_" }).also { it.mkdirs() }
        atualizarEstado()
    }

    private fun pasta(nome: String) = File(base ?: error("Repo não iniciado"), nome).also { it.mkdirs() }
    private fun ler(f: File): JSONObject? = try { if (f.exists()) JSONObject(f.readText()) else null } catch (e: Exception) { null }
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

    private fun online() { if (EstadoOffline.semConexao) { EstadoOffline.semConexao = false; enviarDepois() } }
    private fun offline(quando: Long) { EstadoOffline.semConexao = true; if (quando > 0) EstadoOffline.baixadoEm = quando }

    fun textoBaixado(): String =
        if (EstadoOffline.baixadoEm <= 0) "" else SimpleDateFormat("dd/MM HH:mm", Locale("pt", "BR")).format(Date(EstadoOffline.baixadoEm))

    // ---------------- leitura ----------------
    suspend fun cidades(): List<Cidade> {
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
            val id = c.getString("id")
            r += Cidade(id, c.optString("nome"), c.optString("uf"), c.optString("titulo"), pendentesDa(id).size,
                        categoriaDe(c.optString("categoria")))
        }
        return r
    }

    /** sem internet: a cidade fica no celular e ja pode receber locais; sobe quando a rede voltar */
    suspend fun criarCidade(nome: String, uf: String, categoria: String = CATEGORIA_CIDADE): Cidade {
        try {
            return Api.criarCidade(nome, uf, categoria).also { online() }
        } catch (e: ErroServidor) { if (!e.semConexao) throw e }
        val id = PREFIXO_CIDADE + System.currentTimeMillis()
        val u = if (categoria == CATEGORIA_BACKBONE) "" else uf.trim().uppercase()
        val titulo = if (u.isEmpty()) nome.trim() else "${nome.trim()} - $u"
        gravar(File(pastaCidadesNovas(), "$id.json"), JSONObject().put("id", id).put("nome", nome.trim())
            .put("uf", u).put("titulo", titulo).put("categoria", categoria)
            .put("quando", System.currentTimeMillis()).put("erro", ""))
        atualizarEstado(); offline(0)
        return Cidade(id, nome.trim(), u, titulo, 0, categoria)
    }

    suspend fun diagramas(cid0: String): List<ItemDiagrama> {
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
            offline(c.optLong("quando")); c.getJSONArray("lista")
        }
        // o que esta na fila deste celular vale mais (e os criados sem internet aparecem)
        val itens = LinkedHashMap<String, JSONObject>()
        for (i in 0 until lista.length()) lista.getJSONObject(i).let { itens[it.getString("id")] = it }
        for (f in pasta("fila").listFiles().orEmpty()) {
            val p = ler(f) ?: continue
            if (p.optString("cidade") != cid) continue
            val did = p.getString("diagrama")
            val antigo = itens[did]
            val novo = resumo(did, p.getJSONObject("conteudo")).put("_pendente", true)
                .put("imagens", antigo?.optJSONArray("imagens") ?: JSONArray())
            // a observacao do servidor (arquivo ao lado) vale mais que a de dentro do diagrama
            if (antigo != null && antigo.has("observacao"))
                for (k in listOf("observacao", "observacao_por", "observacao_em")) novo.put(k, antigo.optString(k))
            itens[did] = novo
        }
        for (d in excluidosDa(cid)) itens.remove(d)        // M1.5: excluido aqui, ainda nao enviado
        for ((did, j) in itens) {
            val antes = InfoImagem.lista(j.optJSONArray("imagens"))
            val depois = comFotosPendentes(cid, did, antes)
            if (depois != antes) j.put("imagens", JSONArray(depois.map { it.json() }))
            obsPendente(cid, did)?.let {
                j.put("observacao", it).put("observacao_por", "").put("observacao_em", "aguardando envio")
            }
        }
        return itens.values.map { Api.itemDe(it) }
    }

    /** M0.38: tracados da cidade (linhas do KML). Sem internet: os guardados. */
    suspend fun tracados(cid0: String): List<Tracado> {
        val cid = resolver(cid0)
        if (cidadeLocal(cid)) return emptyList()
        return try {
            val a = Api.tracadosJson(cid)
            gravar(arqTracados(cid), JSONObject().put("tracados", a))
            Tracado.lista(a)
        } catch (e: ErroServidor) {
            if (e.status == 404) emptyList()                    // servidor antigo
            else Tracado.lista(ler(arqTracados(cid))?.optJSONArray("tracados"))
        }
    }

    /** so com internet. Devolve quantos entraram */
    suspend fun adicionarTracados(cid0: String, lista: JSONArray): Int {
        val cid = resolver(cid0)
        if (cidadeLocal(cid)) throw ErroServidor("A cidade ainda não subiu para o servidor.", semConexao = true)
        val r = Api.adicionarTracados(cid, lista)
        gravar(arqTracados(cid), JSONObject().put("tracados", r.optJSONArray("tracados") ?: JSONArray()))
        return r.optJSONArray("adicionados")?.length() ?: 0
    }

    /** M0.39: novo desenho do tracado (so com internet). Devolve a lista nova */
    suspend fun alterarTracado(cid0: String, tid: String, pontos: List<Pair<Double, Double>>): List<Tracado> {
        val cid = resolver(cid0)
        if (cidadeLocal(cid)) throw ErroServidor("A cidade ainda não subiu para o servidor.", semConexao = true)
        val r = Api.alterarTracado(cid, tid, JSONObject().put("pontos", Enlaces.rotaJson(pontos)))
        val a: JSONArray = r.optJSONArray("tracados") ?: JSONArray()
        gravar(arqTracados(cid), JSONObject().put("tracados", a))
        return Tracado.lista(a)
    }

    /** com internet: deixa todos os diagramas da cidade guardados (so os que mudaram) */
    private fun baixarCidade(cid: String, lista: JSONArray) {
        escopo.launch {
            for (i in 0 until lista.length()) {
                val it0 = lista.getJSONObject(i)
                val did = it0.getString("id")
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

    suspend fun abrir(cid0: String, did0: String): Diagrama {
        val cid = resolver(cid0)
        val did = resolver(did0)
        ler(arqFila(cid, did))?.let { p ->       // alterado aqui e nao enviado: vale o daqui
            return Diagrama(did, p.getJSONObject("conteudo"), p.optString("versao_base"))
        }
        return try {
            Api.abrir(cid, did).also {
                gravar(arqCache(cid, did), JSONObject().put("conteudo", it.conteudo).put("versao", it.versao)
                    .put("quando", System.currentTimeMillis()))
                online()
            }
        } catch (e: ErroServidor) {
            if (!e.semConexao) throw e
            val c = ler(arqCache(cid, did)) ?: throw ErroServidor(
                "Sem internet, e este local ainda não foi baixado neste celular.", semConexao = true)
            offline(c.optLong("quando"))
            Diagrama(did, c.getJSONObject("conteudo"), c.optString("versao"))
        }
    }

    // ---------------- escrita ----------------
    suspend fun criarDiagrama(cid0: String, nome: String, conteudo: JSONObject): Diagrama {
        val cid = resolver(cid0)
        if (cidadeLocal(cid)) {         // a cidade ainda nem existe no servidor
            val did = PREFIXO_LOCAL + System.currentTimeMillis()
            enfileirar(cid, did, conteudo, "", criar = true, nome = nome)
            return Diagrama(did, conteudo, "")
        }
        return criarDiagramaNoServidor(cid, nome, conteudo)
    }

    private suspend fun criarDiagramaNoServidor(cid: String, nome: String, conteudo: JSONObject): Diagrama = try {
        Api.criarDiagrama(cid, nome, conteudo).also {
            gravar(arqCache(cid, it.id), JSONObject().put("conteudo", conteudo).put("versao", it.versao)
                .put("quando", System.currentTimeMillis()))
            online()
        }
    } catch (e: ErroServidor) {
        if (!e.semConexao) throw e
        val did = PREFIXO_LOCAL + System.currentTimeMillis()
        enfileirar(cid, did, conteudo, "", criar = true, nome = nome)
        offline(0)
        Diagrama(did, conteudo, "")
    }

    suspend fun salvar(cid0: String, did0: String, conteudo: JSONObject, versaoBase: String,
                       forcar: Boolean = false): Salvo {
        val cid = resolver(cid0)
        val did = resolver(did0)
        val fila = ler(arqFila(cid, did))
        if (fila?.optBoolean("criar") == true) {
            // ainda nem chegou no servidor: so atualiza o que vai ser criado
            enfileirar(cid, did, conteudo, "", criar = true, nome = fila.optString("nome"))
            enviarDepois()
            return Salvo("", false)
        }
        // id local que ja foi criado no servidor: a versao e a da copia guardada
        val vb = if (versaoBase.isEmpty() && did != did0) ler(arqCache(cid, did))?.optString("versao").orEmpty() else versaoBase
        return try {
            val v = Api.salvar(cid, did, conteudo, vb, forcar)
            gravar(arqCache(cid, did), JSONObject().put("conteudo", conteudo).put("versao", v)
                .put("quando", System.currentTimeMillis()))
            arqFila(cid, did).delete()
            atualizarEstado(); online()
            Salvo(v, true)
        } catch (e: ErroServidor) {
            if (!e.semConexao) throw e
            enfileirar(cid, did, conteudo, fila?.optString("versao_base") ?: vb, criar = false, nome = "")
            offline(0)
            Salvo(vb, false)
        }
    }

    /** M1.5: exclui um local (no servidor ele vai pra lixeira). Sem internet: fica na fila e some
     *  do mapa deste celular ja. Devolve se ja chegou ao servidor. */
    suspend fun excluirDiagrama(cid0: String, did0: String, titulo: String): Boolean {
        val cid = resolver(cid0)
        val did = resolver(did0)
        fun limpar() { arqFila(cid, did).delete(); arqCache(cid, did).delete(); tirarDaLista(cid, did); atualizarEstado() }
        // criado sem internet e ainda nao enviado: basta esquecer
        if (cidadeLocal(cid) || ler(arqFila(cid, did))?.optBoolean("criar") == true) { limpar(); return true }
        return try {
            Api.excluirDiagrama(cid, did)
            limpar(); online(); true
        } catch (e: ErroServidor) {
            when {
                e.status == 404 -> { limpar(); true }        // ja tinha sido excluido
                e.semConexao -> {
                    arqFila(cid, did).delete()               // alteracao que ia subir perde o sentido
                    gravar(arqExcluir(cid, did), JSONObject().put("cidade", cid).put("diagrama", did)
                        .put("titulo", titulo).put("quando", System.currentTimeMillis()).put("erro", ""))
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
                           criar: Boolean, nome: String) {
        gravar(arqFila(cid, did), JSONObject().put("cidade", cid).put("diagrama", did)
            .put("conteudo", conteudo).put("versao_base", versaoBase).put("criar", criar)
            .put("nome", nome).put("quando", System.currentTimeMillis()).put("conflito", "").put("erro", ""))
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
        if (f.exists()) return withContext(Dispatchers.IO) { f.readBytes() }
        val b = Api.baixarImagem(id)
        if (Imagens.idDe(b) == id) withContext(Dispatchers.IO) {
            File(pastaImagens(), "$id.tmp").also { it.writeBytes(b) }.renameTo(f)
        }
        return b
    }

    fun imagensPendentes() = if (base == null) 0 else pastaImagensEnviar().listFiles().orEmpty().size

    /** sobe as fotos tiradas sem internet. false se ainda faltou alguma */
    private suspend fun enviarImagensPendentes(): Boolean {
        for (marca in pastaImagensEnviar().listFiles().orEmpty()) {
            val arq = File(pastaImagens(), marca.name)
            if (arq.exists()) try { Api.enviarImagem(arq.readBytes()) } catch (e: ErroServidor) {
                if (e.semConexao || e.status == 401) return false
            }
            marca.delete()
        }
        return true
    }

    // ---------------- fotos do local (M0.36) ----------------
    // Cada foto anexada/removida pelo mapa e uma operacao: com internet vai direto;
    // sem internet fica em fila_fotos e a lista ja mostra (sobe quando a rede voltar).
    private fun pastaFilaFotos() = pasta("fila_fotos")

    private fun opsDeFotos(): List<Pair<File, JSONObject>> =
        pastaFilaFotos().listFiles().orEmpty().filter { it.name.endsWith(".json") }
            .mapNotNull { f -> ler(f)?.let { f to it } }.sortedBy { it.second.optLong("quando") }

    private fun comFotosPendentes(cid: String, did: String, lista: List<InfoImagem>): List<InfoImagem> {
        var r = lista
        for ((_, op) in opsDeFotos()) {
            if (resolver(op.optString("cidade")) != cid || resolver(op.optString("diagrama")) != did) continue
            r = if (op.optString("op") == "remover") r.filter { it.id != op.optString("id") }
                else InfoImagem.lista(JSONArray().put(op.optJSONObject("imagem") ?: JSONObject())).firstOrNull()
                         ?.let { img -> if (r.any { it.id == img.id }) r else r + img } ?: r
        }
        return r
    }

    /** anexa (img) ou remove (idRemover) uma foto do local. Devolve a lista nova e se ja foi ao servidor. */
    suspend fun fotoDoLocal(cid0: String, did0: String, atuais: List<InfoImagem>,
                            img: InfoImagem? = null, idRemover: String = ""): Pair<List<InfoImagem>, Boolean> {
        val cid = resolver(cid0); val did = resolver(did0)
        // fila do mesmo local ainda nao enviada: entra atras dela (a ordem importa)
        val local = cidadeLocal(cid) || did.startsWith(PREFIXO_LOCAL) || opsDeFotos().any { (_, op) ->
            resolver(op.optString("cidade")) == cid && resolver(op.optString("diagrama")) == did }
        if (!local) try {
            val lista = if (img != null) Api.anexarFotoLocal(cid, did, img) else Api.removerFotoLocal(cid, did, idRemover)
            online()
            return lista to true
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
        return nova to false
    }

    private fun obsPendente(cid: String, did: String): String? =
        opsDeFotos().lastOrNull { (_, op) -> op.optString("op") == "observacao" &&
            resolver(op.optString("cidade")) == cid && resolver(op.optString("diagrama")) == did }
            ?.second?.optString("texto")

    /** M0.37: grava a observacao do item. Sem internet fica na mesma fila das fotos.
     *  Devolve (texto, por, quando) e se ja foi ao servidor. */
    suspend fun observacaoDoLocal(cid0: String, did0: String, texto: String): Pair<List<String>, Boolean> {
        val cid = resolver(cid0); val did = resolver(did0)
        val local = cidadeLocal(cid) || did.startsWith(PREFIXO_LOCAL) || opsDeFotos().any { (_, op) ->
            resolver(op.optString("cidade")) == cid && resolver(op.optString("diagrama")) == did }
        if (!local) try {
            val r = Api.observacaoLocal(cid, did, texto)
            online()
            return listOf(r.optString("observacao"), r.optString("observacao_por"), r.optString("observacao_em")) to true
        } catch (e: ErroServidor) {
            if (!e.semConexao) throw e
            offline(0)
        }
        val quando = System.currentTimeMillis()
        gravar(File(pastaFilaFotos(), "$quando-${(1000..9999).random()}.json"),
               JSONObject().put("cidade", cid).put("diagrama", did).put("quando", quando)
                   .put("op", "observacao").put("texto", texto))
        enviarDepois()
        return listOf(texto.trim(), "", "aguardando envio") to false
    }

    fun fotosPendentes() = if (base == null) 0 else opsDeFotos().size

    /** manda as fotos anexadas/removidas sem internet. false se parou por falta de rede */
    private suspend fun enviarFotosDosLocais(): Boolean {
        for ((f, op) in opsDeFotos()) {
            val cid = resolver(op.optString("cidade")); val did = resolver(op.optString("diagrama"))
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
                     p.optBoolean("criar"), p.optString("conflito"), p.optString("erro"), p.optLong("quando"))
        }.plus(pastaCidadesNovas().listFiles().orEmpty().mapNotNull { f ->
            val c = ler(f) ?: return@mapNotNull null
            Pendente(c.optString("id"), "", "Cidade " + c.optString("titulo"), true, "", c.optString("erro"), c.optLong("quando"))
        }).plus(pasta("fila_excluir").listFiles().orEmpty().mapNotNull { f ->
            val e = ler(f) ?: return@mapNotNull null
            Pendente(e.optString("cidade"), e.optString("diagrama"), "Excluir " + e.optString("titulo"), false, "",
                     e.optString("erro"), e.optLong("quando"), excluir = true)
        }).sortedBy { it.quando }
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

    /** manda a fila pro servidor. Devolve quantos foram. */
    suspend fun enviarPendentes(): Int = trava.withLock {
        if (base == null || Api.token == null) return 0
        var enviados = 0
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
                    f.delete()
                    renomearCidade(c.getString("id"), nova.id)
                    enviados++
                } catch (e: ErroServidor) {
                    when {
                        e.semConexao -> { withContext(Dispatchers.Main) { EstadoOffline.semConexao = true }; parar = true; break }
                        e.status == 401 -> { parar = true; break }
                        else -> gravar(f, c.put("erro", e.message ?: "erro"))
                    }
                }
            }
            if (parar) return@withLock enviados
            val arquivos = pasta("fila").listFiles().orEmpty().mapNotNull { f -> ler(f)?.let { f to it } }
                .sortedWith(compareBy({ !it.second.optBoolean("criar") }, { it.second.optLong("quando") }))
            for ((f, p) in arquivos) {
                if (p.optString("conflito").isNotEmpty() || p.optString("erro").isNotEmpty()) continue
                val cid = p.getString("cidade"); val did = p.getString("diagrama")
                if (cidadeLocal(cid)) continue          // a cidade dele ainda nao subiu
                val conteudo = p.getJSONObject("conteudo")
                try {
                    if (p.optBoolean("criar")) {
                        val nome = conteudo.optJSONObject("local")?.optString("nome")?.ifEmpty { null } ?: p.optString("nome")
                        val d = Api.criarDiagrama(cid, nome, conteudo)
                        gravar(arqCache(cid, d.id), JSONObject().put("conteudo", conteudo).put("versao", d.versao)
                            .put("quando", System.currentTimeMillis()))
                        f.delete()
                        renomear(did, d.id)
                    } else {
                        val v = Api.salvar(cid, did, conteudo, p.optString("versao_base"), p.optBoolean("forcar"))
                        gravar(arqCache(cid, did), JSONObject().put("conteudo", conteudo).put("versao", v)
                            .put("quando", System.currentTimeMillis()))
                        f.delete()
                    }
                    enviados++
                    withContext(Dispatchers.Main) { EstadoOffline.semConexao = false }
                } catch (e: ErroServidor) {
                    when {
                        e.semConexao -> { withContext(Dispatchers.Main) { EstadoOffline.semConexao = true }; break }
                        e.status == 401 -> break
                        e.status == 409 -> gravar(f, p.put("conflito",
                            e.extra?.optString("alterado_por").orEmpty().ifEmpty { "Outra pessoa" }))
                        else -> gravar(f, p.put("erro", e.message ?: "erro"))
                    }
                }
            }
            // M1.5: exclusoes (depois das alteracoes: ex. soltar os presos num poste antes de excluir o poste)
            for (f in pasta("fila_excluir").listFiles().orEmpty().sortedBy { it.name }) {
                val e0 = ler(f) ?: continue
                if (e0.optString("erro").isNotEmpty()) continue
                val cid = e0.optString("cidade"); val did = e0.optString("diagrama")
                try {
                    try { Api.excluirDiagrama(cid, did) } catch (e: ErroServidor) { if (e.status != 404) throw e }
                    f.delete(); arqCache(cid, did).delete(); tirarDaLista(cid, did)
                    enviados++
                    withContext(Dispatchers.Main) { EstadoOffline.semConexao = false }
                } catch (e: ErroServidor) {
                    when {
                        e.semConexao -> { withContext(Dispatchers.Main) { EstadoOffline.semConexao = true }; break }
                        e.status == 401 -> break
                        else -> gravar(f, e0.put("erro", e.message ?: "erro"))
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
        enviados
    }

    /** a cidade criada sem internet ganhou id no servidor: os locais dela passam a apontar pra ele */
    private fun renomearCidade(antigo: String, novo: String) {
        gravar(arqRenomeados(), (ler(arqRenomeados()) ?: JSONObject()).put(antigo, novo))
        for (f in pasta("fila").listFiles().orEmpty()) {
            val p = ler(f) ?: continue
            if (p.optString("cidade") != antigo) continue
            p.put("cidade", novo)
            gravar(arqFila(novo, p.getString("diagrama")), p)
            f.delete()
        }
    }

    /** o criado sem internet ganhou id no servidor: troca as referencias (cabos ligados) */
    private fun renomear(antigo: String, novo: String) {
        gravar(arqRenomeados(), (ler(arqRenomeados()) ?: JSONObject()).put(antigo, novo))
        for (f in pasta("fila").listFiles().orEmpty().toList() + pasta("cache").listFiles().orEmpty().toList()) {
            if (!f.name.endsWith(".json") || f.name == "renomeados.json" || f.name.startsWith("lista_") || f.name == "cidades.json") continue
            val j = ler(f) ?: continue
            val c = j.optJSONObject("conteudo") ?: continue
            if (Enlaces.ligados(c).contains(antigo)) {
                val eqs = c.optJSONArray("equipamentos") ?: continue
                for (i in 0 until eqs.length()) eqs.getJSONObject(i).optJSONObject("enlace")?.let {
                    if (it.optString("diagrama") == antigo) it.put("diagrama", novo)
                }
                gravar(f, j)
            }
        }
    }

    /** conflito: manter a versao deste celular (manda por cima) */
    fun manterMinha(p: Pendente) {
        if (p.excluir) {                        // M1.5: exclusao recusada: tenta de novo
            val fe = arqExcluir(p.cidade, p.diagrama)
            ler(fe)?.let { gravar(fe, it.put("erro", "")) }
            atualizarEstado(); enviarDepois(); return
        }
        if (p.diagrama.isEmpty()) {             // cidade recusada: tenta de novo
            val fc = File(pastaCidadesNovas(), "${p.cidade}.json")
            ler(fc)?.let { gravar(fc, it.put("erro", "")) }
            atualizarEstado(); enviarDepois(); return
        }
        val f = arqFila(p.cidade, p.diagrama)
        ler(f)?.let { gravar(f, it.put("conflito", "").put("erro", "").put("forcar", true)) }
        atualizarEstado(); enviarDepois()
    }

    /** conflito: ficar com a do servidor (descarta o que foi feito aqui) */
    fun usarDoServidor(p: Pendente) {
        if (p.excluir) {                        // M1.5: desiste de excluir
            arqExcluir(p.cidade, p.diagrama).delete()
            atualizarEstado(); EstadoOffline.rodada++; return
        }
        if (p.diagrama.isEmpty()) {             // desiste da cidade (e do que foi feito nela)
            File(pastaCidadesNovas(), "${p.cidade}.json").delete()
            pasta("fila").listFiles().orEmpty().filter { ler(it)?.optString("cidade") == p.cidade }.forEach { it.delete() }
            atualizarEstado(); EstadoOffline.rodada++; return
        }
        arqFila(p.cidade, p.diagrama).delete()
        arqCache(p.cidade, p.diagrama).delete()
        atualizarEstado(); EstadoOffline.rodada++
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
            val e = eqs.getJSONObject(i)
            val enl = e.optJSONObject("enlace") ?: continue
            if (e.optString("tipo") == "CABO" && enl.optString("diagrama").isNotEmpty())
                cabos.put(JSONObject().put("id", e.optString("id")).put("nome", e.optString("nome"))
                    .put("fibras", e.optInt("num_portas")).put("enlace", enl))
        }
        return r.put("cabos", cabos)
    }
}
