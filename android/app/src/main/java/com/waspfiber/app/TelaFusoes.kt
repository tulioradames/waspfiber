package com.waspfiber.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.AccountTree
import androidx.compose.material.icons.outlined.Cable
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Dns
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.Hub
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Save
import androidx.compose.material.icons.outlined.Router
import androidx.compose.material.icons.outlined.ViewAgenda
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.BottomAppBar
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.Saver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch
import org.json.JSONObject

// M0.21: na Prancheta (papel) as cores de sinal ficam em tinta mais escura, legiveis
private val VERDE: Color get() = if (Tema.sol) Color(0xFF1F7A4D) else Color(0xFF5AD18A)
private val CINZA_LIVRE: Color get() = if (Tema.sol) Color(0xFF52696D) else Color(0xFFA7BCBB)   // porta vazia: cinza, pra nao parecer sinal
private val AMBAR: Color get() = if (Tema.sol) Color(0xFF935610) else Color(0xFFF2B84B)
private val VERMELHO: Color get() = if (Tema.sol) Color(0xFFB42318) else Color(0xFFE5736A)

private fun corNivel(dbm: Double?) = when (classificarPotencia(dbm)) {
    "ok" -> VERDE; "alerta" -> AMBAR; "critico" -> VERMELHO; else -> Color.Gray
}

@Composable
private fun SeloEq(tipo: String, larguraFixa: Boolean = false) {
    val glifo = when (tipo) {
        Modelo.CABO -> Icons.Outlined.Cable
        Modelo.DIO -> Icons.Outlined.ViewAgenda
        Modelo.ACOMODADOR -> Icons.Outlined.AccountTree
        "OLT" -> Icons.Outlined.Dns
        "SWITCH" -> Icons.Outlined.Hub
        "RB" -> Icons.Outlined.Router
        else -> Icons.Outlined.Dns
    }
    val tinta = MaterialTheme.colorScheme.primary
    Row(modifier = if (larguraFixa) Modifier.width(74.dp) else Modifier,
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(5.dp)) {
        Icon(glifo, null, tint = tinta, modifier = Modifier.size(18.dp))
        Text(if (tipo == Modelo.ACOMODADOR) "ACOMOD." else tipo, color = tinta,
             style = MaterialTheme.typography.labelSmall, maxLines = 1)
    }
}

/** barrinha de ocupacao (3dp) embaixo do cartao: cheia fica ambar */
@Composable
private fun BarraOcupacao(usadas: Int, total: Int, modifier: Modifier = Modifier) {
    val fracao = if (total > 0) (usadas.toFloat() / total).coerceIn(0f, 1f) else 0f
    Box(modifier.fillMaxWidth().height(3.dp).background(MaterialTheme.colorScheme.outlineVariant)) {
        if (fracao > 0f) Box(Modifier.fillMaxWidth(fracao).fillMaxHeight().background(
            if (usadas >= total) AMBAR else MaterialTheme.colorScheme.primary))
    }
}

@Composable
private fun Bolinha(cor: Int?, tamanho: Int = 14) {
    Box(Modifier.size(tamanho.dp), contentAlignment = Alignment.Center) {
        val contorno = MaterialTheme.colorScheme.outline
        val forma = if (cor == null) RoundedCornerShape(2.dp) else CircleShape
        Box(Modifier.size((tamanho - 2).dp)
                .background(cor?.let { Color(it) } ?: Color.Transparent, forma)
                .border(1.dp, contorno.copy(alpha = if (cor == null) 1f else 0.6f), forma))
    }
}

/** M1.6: o diagrama em edicao sobrevive a morte do processo (Android fecha o app em segundo
 *  plano): guarda o JSON como texto. Grande demais nao guarda (limite do Bundle), recarrega. */
private val SalvarModelo = Saver<Modelo?, String>(
    save = { m -> m?.json?.toString()?.takeIf { it.length <= 60_000 } },   // Bundle < ~1 MB no total
    restore = { t -> try { Modelo(JSONObject(t)) } catch (e: Exception) { null } })

/** O diagrama de fusao de um POP / CEO / CTO pelo celular: os equipamentos
 *  (cabos, DIOs, CTO com splitters, OLT...), as portas de cada um e as
 *  fusoes. Grava no mesmo diagrama que o programa de PC abre. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TelaFusoes(cidade: Cidade, item: ItemDiagrama, aoVoltar: () -> Unit,
               aoAbrirOutro: (ItemDiagrama) -> Unit, tratar: (ErroServidor) -> String) {
    val escopo = rememberCoroutineScope()
    val avisos = remember { SnackbarHostState() }
    // M1.6: rememberSaveable - a edicao nao salva volta depois da morte do processo
    var modelo by rememberSaveable(stateSaver = SalvarModelo) { mutableStateOf<Modelo?>(null) }
    var versao by rememberSaveable { mutableStateOf("") }
    var rev by remember { mutableIntStateOf(0) }          // muda a cada edicao: redesenha
    var alterado by rememberSaveable { mutableStateOf(false) }
    var modeloDe by rememberSaveable { mutableStateOf("") }   // M1.6: de qual local e o modelo guardado
    var carregando by remember { mutableStateOf(true) }
    var salvando by remember { mutableStateOf(false) }
    var erro by remember { mutableStateOf("") }
    var conflito by remember { mutableStateOf("") }
    var perguntarSair by remember { mutableStateOf(false) }

    val abertos = remember { mutableStateListOf<String>() }   // equipamentos abertos (pilha)
    var origem by remember { mutableStateOf<Ponta?>(null) }    // escolhendo com quem fundir
    var portaAberta by remember { mutableStateOf<Ponta?>(null) }
    var caminho by remember { mutableStateOf<Ponta?>(null) }        // caminho do sinal
    // fusao em sequencia (o Shift+clique do PC): segura a 1a porta, toca na ultima
    var ancora by remember { mutableStateOf<Ponta?>(null) }
    val lote = remember { mutableStateListOf<Ponta>() }
    var qtdLote by remember { mutableIntStateOf(1) }
    var novoEquipamento by remember { mutableStateOf(false) }
    var novoModulo by remember { mutableStateOf(false) }
    var renomear by remember { mutableStateOf(false) }
    var excluir by remember { mutableStateOf(false) }
    // cabos entre locais (B0.48)
    var outros by remember { mutableStateOf<Map<String, JSONObject>>(emptyMap()) }  // diagramas ligados
    var ligar by remember { mutableStateOf<String?>(null) }          // cabo: escolhendo o local
    var locais by remember { mutableStateOf<List<ItemDiagrama>?>(null) }
    var destino by remember { mutableStateOf<Triple<String, ItemDiagrama, Diagrama>?>(null) }  // escolhendo o cabo la
    var rota by remember { mutableStateOf<RotaPendente?>(null) }
    var desligar by remember { mutableStateOf<String?>(null) }

    fun avisar(t: String) { escopo.launch { avisos.showSnackbar(t) } }
    fun mudou() { rev++; alterado = true }
    /** M0.18: aviso com "Desfazer" (fica ~10 s na tela) */
    fun avisarComDesfazer(t: String, desfazer: () -> Unit) {
        escopo.launch {
            avisos.currentSnackbarData?.dismiss()
            val r = avisos.showSnackbar(t, actionLabel = "Desfazer",
                                        duration = androidx.compose.material3.SnackbarDuration.Long)
            if (r == androidx.compose.material3.SnackbarResult.ActionPerformed) desfazer()
        }
    }

    /** manterEdicao: voltou da morte do processo com edicao nao salva - fica com ela (M1.6) */
    fun carregar(manterEdicao: Boolean = false) {
        carregando = true; erro = ""
        escopo.launch {
            try {
                val atual = modelo
                val conteudo: JSONObject
                if (manterEdicao && atual != null && alterado && modeloDe == item.id) {
                    conteudo = atual.json
                } else {
                    val d = Repo.abrir(cidade.id, item.id)
                    modelo = Modelo(d.conteudo); versao = d.versao; alterado = false; modeloDe = item.id
                    conteudo = d.conteudo
                }
                rev++
                abertos.removeAll { modelo?.equipamento(it) == null }
                // os locais ligados por cabo (pro sinal atravessar), em cadeia
                val mapa = HashMap<String, JSONObject>()
                val fila = ArrayDeque(Enlaces.ligados(conteudo))
                while (fila.isNotEmpty() && mapa.size < Enlaces.MAX_DIAGRAMAS) {
                    val did = fila.removeFirst()
                    if (did == item.id || did in mapa) continue
                    try {
                        val o = Repo.abrir(cidade.id, did)
                        mapa[did] = o.conteudo
                        fila.addAll(Enlaces.ligados(o.conteudo))
                    } catch (e: ErroServidor) { if (e.status == 401) throw e }
                }
                outros = mapa
            } catch (e: ErroServidor) { erro = tratar(e) }
            carregando = false
        }
    }
    LaunchedEffect(item.id) { carregar(manterEdicao = true) }

    /** grava o enlace dos dois lados: primeiro o outro local, depois este */
    fun aplicarEnlace(rp: RotaPendente, pontos: List<Pair<Double, Double>>, metros: Double) {
        val m0 = modelo ?: return
        val eq = m0.equipamento(rp.cabo) ?: return
        val fibras = eq.modulos.firstOrNull()?.portas?.size ?: 0
        salvando = true
        escopo.launch {
            // M1.6: copia de antes, pra desfazer o lado de la se o lado de ca nao gravar
            val destinoAntes = JSONObject(rp.conteudoDestino.toString())
            val enlaceAntes = Enlaces.enlace(m0.json, rp.cabo)?.let { JSONObject(it.toString()) }
            var salvoLa: Salvo? = null
            try {
                val dm = Modelo(rp.conteudoDestino)
                val caboLa = rp.caboDestino ?: dm.adicionarEquipamento(Modelo.CABO, eq.nome, fibras,
                    Enlaces.fibrasPorTubo(m0.json, rp.cabo)).id
                val antigo = Enlaces.enlace(m0.json, rp.cabo)
                val saidaAqui = antigo?.optString("saida")?.ifEmpty { null } ?: Enlaces.pontaDeSaida(m0, rp.cabo, "B")
                val antigoLa = Enlaces.enlace(rp.conteudoDestino, caboLa)
                val saidaLa = antigoLa?.optString("saida")?.ifEmpty { null } ?: Enlaces.pontaDeSaida(dm, caboLa, "A")
                Enlaces.definir(rp.conteudoDestino, caboLa, JSONObject().put("diagrama", item.id).put("cabo", rp.cabo)
                    .put("titulo", item.titulo).put("saida", saidaLa).put("saida_outro", saidaAqui)
                    .put("rota", Enlaces.rotaJson(pontos.reversed())).put("metros", metros))
                salvoLa = Repo.salvar(cidade.id, rp.destino.id, rp.conteudoDestino, rp.versaoDestino)
                Enlaces.definir(m0.json, rp.cabo, JSONObject().put("diagrama", rp.destino.id).put("cabo", caboLa)
                    .put("titulo", rp.destino.titulo).put("saida", saidaAqui).put("saida_outro", saidaLa)
                    .put("rota", Enlaces.rotaJson(pontos)).put("metros", metros))
                outros = outros + (rp.destino.id to rp.conteudoDestino)
                rev++
                versao = Repo.salvar(cidade.id, item.id, m0.json, versao).versao
                alterado = false
                avisar("Cabo ligado a ${rp.destino.titulo} (${formatarMetros(metros)})")
            } catch (e: ErroServidor) {
                val msg = if (e.status == 409) "Alguém salvou um dos locais agora. Abra de novo e repita." else tratar(e)
                // M1.6: o lado de la ja gravou e o de ca nao: desfaz la (nunca fica ligado de um lado so)
                val la = salvoLa
                if (la != null) {
                    Enlaces.definir(m0.json, rp.cabo, enlaceAntes)
                    outros = outros + (rp.destino.id to destinoAntes)
                    rev++
                    val desfeito = try {
                        Repo.salvar(cidade.id, rp.destino.id, destinoAntes, la.versao); true
                    } catch (e2: ErroServidor) { false }
                    avisar(if (desfeito) "$msg O cabo não foi ligado." else
                        "$msg Atenção: o cabo ficou ligado só em ${rp.destino.titulo}. Abra ${rp.destino.titulo} e desligue o cabo.")
                } else avisar(msg)
            } catch (e: ErroModelo) { avisar(e.message ?: "Não foi possível") }
            finally { salvando = false }
        }
    }

    fun desfazerEnlace(cabo: String) {
        val m0 = modelo ?: return
        val enl = Enlaces.enlace(m0.json, cabo) ?: return
        salvando = true
        escopo.launch {
            // M1.6: se o lado de ca nao gravar, religa o lado de la (nunca fica de um lado so)
            var desfeitoLa: Triple<String, JSONObject, Salvo>? = null      // diagrama, conteudo de antes, salvo
            val enlaceAntes = JSONObject(enl.toString())
            try {
                val did = enl.optString("diagrama")
                try {
                    val d = Repo.abrir(cidade.id, did)
                    val outroCabo = enl.optString("cabo")
                    if (Enlaces.enlace(d.conteudo, outroCabo)?.optString("diagrama") == item.id) {
                        val antes = JSONObject(d.conteudo.toString())
                        Enlaces.definir(d.conteudo, outroCabo, null)
                        desfeitoLa = Triple(did, antes, Repo.salvar(cidade.id, did, d.conteudo, d.versao))
                    }
                } catch (e: ErroServidor) { if (e.status != 404) throw e }
                Enlaces.definir(m0.json, cabo, null)
                outros = outros - did
                rev++
                versao = Repo.salvar(cidade.id, item.id, m0.json, versao).versao
                alterado = false
                avisar("Cabo desligado")
            } catch (e: ErroServidor) {
                val msg = tratar(e)
                val la = desfeitoLa
                if (la != null) {
                    Enlaces.definir(m0.json, cabo, enlaceAntes)
                    outros = outros + (la.first to la.second)
                    rev++
                    val ok = try { Repo.salvar(cidade.id, la.first, la.second, la.third.versao); true }
                             catch (e2: ErroServidor) { false }
                    avisar(if (ok) "$msg O cabo continua ligado." else
                        "$msg Atenção: o cabo ficou desligado só do outro lado (${enl.optString("titulo")}). Desligue de novo.")
                } else avisar(msg)
            }
            finally { salvando = false }
        }
    }

    fun salvar(forcar: Boolean = false, depois: () -> Unit = {}) {
        val m = modelo ?: return
        salvando = true
        escopo.launch {
            try {
                val sv = Repo.salvar(cidade.id, item.id, m.json, versao, forcar)
                versao = sv.versao
                alterado = false
                avisar(if (sv.enviado) "Salvo no servidor" else "Sem internet: salvo no celular, envia quando a rede voltar")
                depois()
            } catch (e: ErroServidor) {
                if (e.status == 409) conflito = e.extra?.optString("alterado_por").orEmpty().ifEmpty { "Outra pessoa" }
                else avisar(tratar(e))
            } finally { salvando = false }
        }
    }

    fun abrirOutroLado(cabo: String) {
        val m0 = modelo ?: return
        val enl = Enlaces.enlace(m0.json, cabo) ?: return
        val alvo = itemMinimo(enl.optString("diagrama"), enl.optString("titulo"))
        if (alterado) salvar { aoAbrirOutro(alvo) } else aoAbrirOutro(alvo)
    }

    BackHandler(enabled = origem != null || lote.isNotEmpty() || abertos.isNotEmpty() || alterado) {
        when {
            origem != null -> { origem = null; qtdLote = 1 }
            lote.isNotEmpty() -> { lote.clear(); ancora = null }
            abertos.isNotEmpty() -> abertos.removeAt(abertos.lastIndex)
            else -> perguntarSair = true
        }
    }

    val m = modelo
    val eqAberto = abertos.lastOrNull()?.let { id -> rev.let { m?.equipamento(id) } }
    val comp = remember(rev, outros, m) { m?.let { Enlaces.composta(it.json, item.id, outros) } }

    rota?.let { rp ->
        val aqui = m?.let { coordenadaDoLocal(it.json) } ?: item.lat?.let { la -> item.lon?.let { la to it } }
        val la = coordenadaDoLocal(rp.conteudoDestino) ?: rp.destino.lat?.let { a -> rp.destino.lon?.let { a to it } }
        if (aqui == null || la == null) {
            AlertDialog(onDismissRequest = { rota = null },
                title = { Text("Falta a localização") },
                text = { Text("Marque no mapa a localização de " + (if (aqui == null) item.titulo else rp.destino.titulo) +
                              " antes de traçar o cabo.") },
                confirmButton = { TextButton(onClick = { rota = null }) { Text("OK") } })
        } else {
            TelaRota(aqui, item.tipo.ifEmpty { m?.json?.optJSONObject("local")?.optString("tipo").orEmpty() }, item.titulo,
                     la, rp.destino.tipo.ifEmpty { rp.conteudoDestino.optJSONObject("local")?.optString("tipo").orEmpty() },
                     rp.destino.titulo, rp.inicial,
                     aoConcluir = { pts, metros -> rota = null; aplicarEnlace(rp, pts, metros) },
                     aoCancelar = { rota = null })
            return
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(avisos) },
        topBar = { Column {
            TopAppBar(
                navigationIcon = {
                    IconButton(onClick = {
                        when {
                            origem != null -> { origem = null; qtdLote = 1 }
                            lote.isNotEmpty() -> { lote.clear(); ancora = null }
                            abertos.isNotEmpty() -> abertos.removeAt(abertos.lastIndex)
                            alterado -> perguntarSair = true
                            else -> aoVoltar()
                        }
                    }) { Icon(Icons.AutoMirrored.Outlined.ArrowBack, "Voltar") }
                },
                title = {
                    Column {
                        Text(when {
                            origem != null -> "Fundir com..."
                            eqAberto != null -> eqAberto.nome
                            else -> "Fusões"
                        }, style = MaterialTheme.typography.titleLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(item.titulo + if (alterado) "  •  não salvo" else "", fontSize = 12.sp,
                             color = if (alterado) AMBAR else MaterialTheme.colorScheme.onSurfaceVariant,
                             maxLines = 1)
                    }
                },
                actions = {
                    if (origem == null && eqAberto != null) {
                        if (eqAberto.tipo !in listOf(Modelo.DIO, Modelo.CABO))
                            IconButton(onClick = { novoModulo = true }) { Icon(Icons.Outlined.Add, "Adicionar") }
                        // M0.17: renomear/excluir no menu "mais" (a lixeira longe do Salvar)
                        var menu by remember { mutableStateOf(false) }
                        Box {
                            IconButton(onClick = { menu = true }) {
                                Icon(Icons.Outlined.MoreVert, "Mais opções")
                            }
                            androidx.compose.material3.DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                                androidx.compose.material3.DropdownMenuItem(
                                    text = { Text("Renomear") },
                                    leadingIcon = { Icon(Icons.Outlined.Edit, null) },
                                    onClick = { menu = false; renomear = true })
                                androidx.compose.material3.DropdownMenuItem(
                                    text = { Text("Excluir equipamento", color = MaterialTheme.colorScheme.error) },
                                    leadingIcon = { Icon(Icons.Outlined.Delete, null, tint = MaterialTheme.colorScheme.error) },
                                    onClick = { menu = false; excluir = true })
                            }
                        }
                    }
                    IconButton(onClick = { salvar() }, enabled = alterado && !salvando) {
                        if (salvando) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
                        else Icon(Icons.Outlined.Save, "Salvar",
                                  tint = if (alterado) MaterialTheme.colorScheme.primary
                                         else MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
            FaixaOffline()
        } },
        bottomBar = {
            if (lote.isNotEmpty() && origem == null && m != null) BottomAppBar(containerColor = MaterialTheme.colorScheme.surface) {
                Column(Modifier.weight(1f).padding(start = 8.dp)) {
                    val e0 = m.equipamento(lote.first().eq)
                    val rot = { pt: Ponta -> e0?.modulos?.firstOrNull { it.id == pt.modulo }
                        ?.portas?.firstOrNull { it.ponta == pt }?.rotulo ?: pt.porta.toString() }
                    Text(if (lote.size == 1) "Toque na ÚLTIMA porta da sequência"
                         else "${lote.size} portas: ${rot(lote.first())} a ${rot(lote.last())}", fontSize = 15.sp)
                    Text(if (lote.size == 1) "(ou segure outra porta para recomecar)" else "segure outra porta para recomecar",
                         fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                TextButton(onClick = { lote.clear(); ancora = null }) { Text("Cancelar") }
                Button(onClick = {
                    qtdLote = lote.size; origem = lote.first(); lote.clear(); ancora = null
                }, enabled = lote.size > 1) { Text("Fundir com...") }
            }
        },
        floatingActionButton = {
            if (m != null && origem == null && eqAberto == null) ExtendedFloatingActionButton(
                onClick = { novoEquipamento = true },
                containerColor = MaterialTheme.colorScheme.primary,
                contentColor = MaterialTheme.colorScheme.onPrimary,
                icon = { Icon(Icons.Outlined.Add, null) }, text = { Text("Equipamento") })
        },
    ) { pad ->
        Box(Modifier.fillMaxSize().padding(pad)) {
            when {
                carregando -> CircularProgressIndicator(Modifier.align(Alignment.Center))
                m == null -> Column(Modifier.align(Alignment.Center).padding(24.dp),
                                    horizontalAlignment = Alignment.CenterHorizontally) {
                    Text(erro.ifEmpty { "Não foi possível abrir." }, color = MaterialTheme.colorScheme.error)
                    TextButton(onClick = { carregar() }) { Text("Tentar de novo") }
                }
                origem != null -> EscolherDestino(m, origem!!, rev, qtdLote) { destino, qtd, rotulo ->
                    try {
                        val antes = m.fusoes().map { it.id }.toSet()
                        val n = if (qtd <= 1) { m.criarFusao(origem!!, destino, rotulo); 1 }
                                else m.criarEmSequencia(origem!!, destino, qtd, rotulo)
                        origem = null; qtdLote = 1
                        mudou()
                        val novas = m.fusoes().map { it.id }.filter { it !in antes }
                        avisarComDesfazer(if (n == 1) "Fusão criada" else "$n fusões criadas") {
                            novas.forEach { m.removerFusao(it) }
                            mudou()
                            avisar(if (novas.size == 1) "Fusão desfeita" else "${novas.size} fusões desfeitas")
                        }
                    } catch (e: ErroModelo) { avisar(e.message ?: "Não foi possível") }
                }
                eqAberto != null -> PortasDoEquipamento(m, eqAberto, rev, comp!!.calcularPotencias(), topo = if (eqAberto.tipo != Modelo.CABO) null else ({
                    CartaoEnlace(Enlaces.enlace(m.json, eqAberto.id),
                        aoLigar = {
                            ligar = eqAberto.id; locais = null
                            escopo.launch { try { locais = Repo.diagramas(cidade.id) } catch (e: ErroServidor) { ligar = null; avisar(tratar(e)) } }
                        },
                        aoAbrir = { abrirOutroLado(eqAberto.id) },
                        aoRota = {
                            val enl = Enlaces.enlace(m.json, eqAberto.id)!!
                            escopo.launch {
                                try {
                                    val did = enl.optString("diagrama")
                                    val d = Repo.abrir(cidade.id, did)
                                    val dest = (try { Repo.diagramas(cidade.id) } catch (e: ErroServidor) { emptyList() })
                                        .firstOrNull { it.id == did } ?: itemMinimo(did, enl.optString("titulo"))
                                    rota = RotaPendente(eqAberto.id, dest, d.conteudo, d.versao, enl.optString("cabo"), Enlaces.rota(enl))
                                } catch (e: ErroServidor) { avisar(tratar(e)) }
                            }
                        },
                        aoDesligar = { desligar = eqAberto.id })
                }), marcadas = lote.toSet(), aoSegurar = { p ->
                    ancora = p; lote.clear(); lote.add(p)
                }) { p ->
                    val a = ancora
                    val segue = Enlaces.pontasDeSaida(m)[p]
                    if (a != null) {
                        if (p.eq == a.eq && p.modulo == a.modulo) {
                            val nums = m.equipamento(p.eq)?.modulos?.firstOrNull { it.id == p.modulo }
                                ?.portas?.map { it.ponta.porta }.orEmpty()
                            val (de, ate) = if (a.porta <= p.porta) a.porta to p.porta else p.porta to a.porta
                            lote.clear()
                            lote.addAll(nums.filter { it in de..ate }.map { Ponta(p.eq, p.modulo, it) })
                        } else avisar("Marque portas da mesma ponta / do mesmo splitter (ou Cancelar).")
                    } else if (segue != null && m.fusoesNa(p).isEmpty())
                        avisar("Esta ponta segue no cabo até $segue. Faça as fusões na outra ponta.")
                    else if (m.fusoesNa(p).isEmpty() && !m.ehAtivo(p.eq)) origem = p else portaAberta = p
                }
                else -> ListaEquipamentos(m, rev) { abertos.add(it) }
            }
        }
    }

    // ---------- dialogos ----------
    caminho?.let { p -> if (comp != null) DialogoCaminho(comp, p, rev) { caminho = null } }
    ligar?.let { cabo ->
        DialogoEscolherLocal(locais, item.id, aoFechar = { ligar = null }, aoEscolher = { dest ->
            ligar = null
            escopo.launch {
                try { destino = Triple(cabo, dest, Repo.abrir(cidade.id, dest.id)) } catch (e: ErroServidor) { avisar(tratar(e)) }
            }
        })
    }
    destino?.let { (cabo, dest, d) ->
        val fibras = m?.equipamento(cabo)?.modulos?.firstOrNull()?.portas?.size ?: 0
        DialogoEscolherCaboDestino(dest, d.conteudo, fibras, aoFechar = { destino = null }, aoEscolher = { caboLa ->
            destino = null
            rota = RotaPendente(cabo, dest, d.conteudo, d.versao, caboLa, emptyList())
        })
    }
    desligar?.let { cabo ->
        AlertDialog(onDismissRequest = { desligar = null },
            title = { Text("Desligar o cabo?") },
            text = { Text("A rota no mapa e a ligação com o outro local saem. As fusões de cada local continuam.") },
            confirmButton = { TextButton(onClick = { desligar = null; desfazerEnlace(cabo) }) {
                Text("Desligar", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton(onClick = { desligar = null }) { Text("Cancelar") } })
    }
    portaAberta?.let { p ->
        if (m != null) DialogoPorta(m, p, rev,
            aoPotencia = { dbm, todas ->
                try {
                    if (todas) m.definirPotenciaNoModulo(p.eq, p.modulo, dbm) else m.definirPotencia(p, dbm)
                    mudou(); null
                } catch (x: ErroModelo) { x.message }
            },
            aoCaminho = { portaAberta = null; caminho = p },
            aoFechar = { portaAberta = null },
            aoRotulo = { id, r -> m.definirRotulo(id, r); mudou() },
            aoRemover = { id -> m.removerFusao(id); mudou(); avisar("Fusão removida") },
            aoFundir = { portaAberta = null; origem = p },
            aoIr = { outra -> portaAberta = null; abertos.add(outra.eq) })
    }
    if (novoEquipamento && m != null) DialogoNovoEquipamento(m.tiposPermitidos(),
        aoFechar = { novoEquipamento = false },
        existentes = m.equipamentos().map { it.nome },
        aoCriar = { tipo, nome, qtd, fpt, sp ->
            try {
                val e = m.adicionarEquipamento(tipo, nome, qtd, fpt, sp)
                novoEquipamento = false; mudou(); abertos.add(e.id)
                null
            } catch (x: ErroModelo) { x.message }
        })
    if (novoModulo && m != null && eqAberto != null) DialogoNovoModulo(eqAberto.tipo,
        aoFechar = { novoModulo = false },
        aoCriar = { tipo, portas ->
            try {
                when (eqAberto.tipo) {
                    Modelo.ACOMODADOR -> m.adicionarSplitter(eqAberto.id, tipo)
                    "OLT" -> m.adicionarPlaca(eqAberto.id, tipo)
                    else -> m.adicionarGrupamento(eqAberto.id, tipo, portas)
                }
                novoModulo = false; mudou(); null
            } catch (x: ErroModelo) { x.message }
        })
    if (renomear && m != null && eqAberto != null) {
        var nome by remember { mutableStateOf(eqAberto.nome) }
        AlertDialog(onDismissRequest = { renomear = false },
            title = { Text("Renomear") },
            text = { OutlinedTextField(nome, { nome = it }, singleLine = true, label = { Text("Nome") }) },
            confirmButton = { TextButton(onClick = {
                try { m.renomearEquipamento(eqAberto.id, nome); mudou(); renomear = false }
                catch (x: ErroModelo) { avisar(x.message ?: "") }
            }) { Text("OK") } },
            dismissButton = { TextButton(onClick = { renomear = false }) { Text("Cancelar") } })
    }
    if (excluir && m != null && eqAberto != null) {
        val n = m.fusoes().count { it.a.eq == eqAberto.id || it.b.eq == eqAberto.id }
        AlertDialog(onDismissRequest = { excluir = false },
            title = { Text("Excluir ${eqAberto.nome}?") },
            text = { Text(if (n > 0) (if (n == 1) "A fusão dele também sai do diagrama." else "As $n fusões dele também saem do diagrama.") else "Ele não tem fusões.") },
            confirmButton = { TextButton(onClick = {
                m.removerEquipamento(eqAberto.id); abertos.remove(eqAberto.id)
                excluir = false; mudou()
            }) { Text("Excluir", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton(onClick = { excluir = false }) { Text("Cancelar") } })
    }
    if (perguntarSair) AlertDialog(onDismissRequest = { perguntarSair = false },
        title = { Text("Salvar as alterações?") },
        text = { Text("As fusões feitas aqui ainda não foram para o servidor.") },
        confirmButton = { TextButton(onClick = { perguntarSair = false; salvar { aoVoltar() } }) { Text("Salvar") } },
        dismissButton = { TextButton(onClick = { perguntarSair = false; aoVoltar() }) {
            Text("Descartar", color = MaterialTheme.colorScheme.error) } })
    if (conflito.isNotEmpty()) AlertDialog(onDismissRequest = { conflito = "" },
        title = { Text("Outra pessoa salvou") },
        text = { Text("$conflito salvou este diagrama depois que você abriu. Salvar o seu por cima " +
                      "(o dele fica no histórico do servidor) ou recarregar e perder o que fez aqui?") },
        confirmButton = { TextButton(onClick = { conflito = ""; salvar(forcar = true) }) { Text("Salvar por cima") } },
        dismissButton = { TextButton(onClick = { conflito = ""; carregar() }) { Text("Recarregar") } })
}

// ---------------- lista de equipamentos ----------------
@Composable
private fun ListaEquipamentos(m: Modelo, rev: Int, aoAbrir: (String) -> Unit) {
    val eqs = remember(rev) { m.equipamentos() }
    val nFus = remember(rev) { m.fusoes().size }
    LazyColumn(contentPadding = PaddingValues(16.dp, 16.dp, 16.dp, 96.dp),
               verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item {
            Text("${quantos(eqs.size, "equipamento")}  •  ${quantos(nFus, "fusão", "fusões")}",
                 color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp,
                 modifier = Modifier.padding(4.dp))
        }
        if (eqs.isEmpty()) item {
            Text("Nenhum equipamento ainda. Toque em \"Equipamento\" para adicionar o cabo que chega, " +
                 "o acomodador com os splitters...", color = MaterialTheme.colorScheme.onSurfaceVariant,
                 modifier = Modifier.padding(16.dp))
        }
        items(eqs, key = { it.id }) { e ->
            val (usadas, total) = m.ocupacao(e)
            Card(onClick = { aoAbrir(e.id) }, modifier = Modifier.fillMaxWidth(),
                 colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                Row(Modifier.padding(16.dp, 16.dp, 16.dp, 14.dp), verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.width(78.dp)) { SeloEq(e.tipo, larguraFixa = true) }   // coluna fixa: nomes alinhados
                    Spacer(Modifier.width(6.dp))
                    Column(Modifier.weight(1f)) {
                        Text(e.nome, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        Text(when (e.tipo) {
                            Modelo.CABO -> "$total fibras" + (Enlaces.enlace(m.json, e.id)?.let { "  →  " + it.optString("titulo") } ?: "")
                            Modelo.DIO -> "$total portas"
                            Modelo.ACOMODADOR -> quantos(e.modulos.size, "splitter")
                            else -> "${quantos(e.modulos.size, "módulo", "módulos")}, ${quantos(total, "porta")}"
                        }, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Text("$usadas/$total", fontSize = 14.sp, style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"),
                         color = if (total > 0 && usadas >= total) AMBAR else MaterialTheme.colorScheme.onSurfaceVariant)
                }
                BarraOcupacao(usadas, total)
            }
        }
    }
}

// ---------------- portas de um equipamento ----------------
@Composable
@OptIn(ExperimentalFoundationApi::class)
private fun PortasDoEquipamento(m: Modelo, e: InfoEquipamento, rev: Int, pot: Modelo.Potencias,
                                topo: (@Composable () -> Unit)?, marcadas: Set<Ponta> = emptySet(),
                                aoSegurar: (Ponta) -> Unit = {}, aoTocar: (Ponta) -> Unit) {
    val fusoes = remember(rev) { m.fusoes() }
    val saidas = remember(rev) { Enlaces.pontasDeSaida(m) }
    val ctxDica = androidx.compose.ui.platform.LocalContext.current
    var dicaFechada by remember { mutableStateOf(Preferencias.dicaPortasFechada(ctxDica)) }
    val textoSinal = if (pot.fontes.isNotEmpty()) null
        else if (e.tipo in Modelo.ATIVOS) "Toque numa porta para informar a potência de saída (dBm). " +
             "O sinal segue por toda a rota deste diagrama."
        else if (m.equipamentos().any { it.tipo == "OLT" })
             "Sem sinal neste diagrama: informe a potência nas portas da OLT."
        else "Sem sinal aqui: ligue o cabo de entrada a um POP com a potência da OLT informada."
    Box(Modifier.fillMaxSize()) {
    LazyColumn(contentPadding = PaddingValues(bottom = 24.dp)) {
        if (topo != null) item { topo() }
        // M0.18: um aviso so (antes eram tres linhas empilhadas); o X fecha a
        // dica de vez; a falta de sinal continua aparecendo enquanto valer
        val mostrarDica = !dicaFechada && e.modulos.isNotEmpty()
        if (textoSinal != null || mostrarDica) item {
            Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = RoundedCornerShape(10.dp),
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp)) {
                Row(verticalAlignment = Alignment.Top) {
                    Column(Modifier.weight(1f).padding(start = 14.dp, top = 10.dp, bottom = 10.dp),
                           verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        if (textoSinal != null) Text(textoSinal, fontSize = 12.sp,
                                                     color = MaterialTheme.colorScheme.onSurface)
                        if (mostrarDica) Text("Dica: segure uma porta e toque em outra para " +
                                "marcar várias e fundir em sequência.", fontSize = 11.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    if (mostrarDica) IconButton(onClick = { dicaFechada = true; Preferencias.fecharDicaPortas(ctxDica) }) {
                        Icon(Icons.Outlined.Close, "Fechar dica",
                             tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    } else Spacer(Modifier.width(14.dp))
                }
            }
        }
        if (e.modulos.isEmpty()) item {
            Text(when (e.tipo) {
                Modelo.ACOMODADOR -> "Sem splitters. Toque em + para adicionar."
                "OLT" -> "Sem placas. Toque em + para adicionar."
                else -> "Sem portas. Toque em + para adicionar um grupamento."
            }, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(20.dp))
        }
        for (mod in e.modulos) {
            item(key = "h-" + mod.id) {
                Text(mod.nome, style = MaterialTheme.typography.titleSmall,
                     color = MaterialTheme.colorScheme.primary,
                     modifier = Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.background)
                         .padding(horizontal = 16.dp, vertical = 8.dp))
            }
            items(mod.portas, key = { "p-" + mod.id + "-" + it.ponta.porta }) { p ->
                val minhas = fusoes.filter { it.a == p.ponta || it.b == p.ponta }
                val limite = m.limite(p.ponta)
                val marcada = p.ponta in marcadas
                Row(Modifier.fillMaxWidth()
                        .heightIn(min = 52.dp)
                        .background(if (marcada) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surface)
                        .combinedClickable(onClick = { aoTocar(p.ponta) }, onLongClick = { aoSegurar(p.ponta) })
                        .padding(horizontal = 16.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    // a porta do DIO mostra a cor ABNT da fibra que chega nela
                    Bolinha(p.corFibra ?: minhas.firstNotNullOfOrNull { m.corDaFibra(m.outraPonta(it, p.ponta)) })
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Row(verticalAlignment = Alignment.Bottom) {
                            Text(p.rotulo, fontSize = 15.sp, color = MaterialTheme.colorScheme.onSurface)
                            p.nomeCor?.let { Text("  $it", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                            if (minhas.isEmpty() && saidas[p.ponta] == null)
                                Text("  ·  livre", color = CINZA_LIVRE, fontSize = 12.sp)
                        }
                        val segue = saidas[p.ponta]
                        if (minhas.isEmpty() && segue != null)
                            Text("segue no cabo até $segue", color = MaterialTheme.colorScheme.onSurfaceVariant,
                                 fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        for (f in minhas) {
                            Text(m.nomeCurto(m.outraPonta(f, p.ponta)), fontSize = 13.sp,
                                 color = MaterialTheme.colorScheme.onSurfaceVariant,
                                 maxLines = 1, overflow = TextOverflow.Ellipsis)
                            if (f.rotulo.isNotEmpty())
                                Text(f.rotulo, fontSize = 12.sp, color = AMBAR)
                        }
                        if (limite > 1 && minhas.size < limite && minhas.isNotEmpty())
                            Text("duplex: cabe mais ${limite - minhas.size}", fontSize = 11.sp, color = VERDE)
                    }
                    val fonte = pot.fontes[p.ponta]
                    val chega = pot.portas[p.ponta]
                    if (fonte != null || chega != null) Column(horizontalAlignment = Alignment.End,
                                                               modifier = Modifier.padding(start = 8.dp)) {
                        val v = fonte ?: chega!!
                        Text(formatarDbm(v), fontSize = 13.sp, fontWeight = FontWeight.SemiBold,
                             style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"),
                             color = if (fonte != null) MaterialTheme.colorScheme.primary else corNivel(v))
                        if (fonte != null) Text("saída", fontSize = 10.sp, color = MaterialTheme.colorScheme.primary)
                    }
                }
                HorizontalDivider(Modifier.padding(start = 42.dp), color = MaterialTheme.colorScheme.outlineVariant)
            }
        }
    }
    if (marcadas.isNotEmpty()) Surface(color = MaterialTheme.colorScheme.inverseSurface,
                                       shape = RoundedCornerShape(20.dp),
                                       modifier = Modifier.align(Alignment.BottomCenter).padding(16.dp)) {
        Text("Marcando: toque na última porta da sequência.", fontSize = 13.sp,
             color = MaterialTheme.colorScheme.inverseOnSurface,
             modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp))
    }
    }   // Box
}

// ---------------- escolher a outra ponta ----------------
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun EscolherDestino(m: Modelo, origem: Ponta, rev: Int, qtdInicial: Int = 1,
                            aoEscolher: (Ponta, Int, String) -> Unit) {
    val eqs = remember(rev) { m.equipamentos() }
    val saidas = remember(rev) { Enlaces.pontasDeSaida(m) }
    var eqId by remember { mutableStateOf<String?>(null) }
    var modId by remember { mutableStateOf<String?>(null) }
    var qtd by remember { mutableStateOf(qtdInicial.coerceAtLeast(1).toString()) }
    var rotulo by remember { mutableStateOf("") }
    val eq = eqId?.let { id -> eqs.firstOrNull { it.id == id } }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(14.dp),
           verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)) {
            Column(Modifier.padding(14.dp)) {
                val n = qtd.toIntOrNull() ?: 1
                Text(if (n > 1) "De ($n portas em sequência)" else "De", fontSize = 12.sp,
                     color = MaterialTheme.colorScheme.onSurfaceVariant)
                val ultima = m.equipamento(origem.eq)?.modulos?.firstOrNull { it.id == origem.modulo }
                    ?.portas?.firstOrNull { it.ponta.porta == origem.porta + n - 1 }?.rotulo
                Text(m.nomePonta(origem) + if (n > 1 && ultima != null) "  até  $ultima" else "",
                     fontSize = 16.sp, color = MaterialTheme.colorScheme.onSurface)
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            OutlinedTextField(qtd, { qtd = it.filter(Char::isDigit).take(3) }, singleLine = true,
                              label = { Text("Em sequência") },
                              keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                              modifier = Modifier.width(130.dp))
            OutlinedTextField(rotulo, { rotulo = it }, singleLine = true,
                              label = { Text("Rótulo (opcional)") }, modifier = Modifier.weight(1f))
        }
        if ((qtd.toIntOrNull() ?: 1) > 1)
            Text("Liga ${qtd} portas seguidas: esta e as próximas com a escolhida e as próximas. " +
                 "Use # no rótulo para numerar (ex.: Cliente #).", fontSize = 12.sp,
                 color = MaterialTheme.colorScheme.onSurfaceVariant)

        Text("Para", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            for (e in eqs) FilterChip(selected = e.id == eqId, onClick = {
                eqId = e.id
                // primeiro lado/modulo que tem porta livre
                modId = e.modulos.firstOrNull { md -> md.portas.any { m.livre(it.ponta) && it.ponta != origem } }?.id
                    ?: e.modulos.firstOrNull()?.id
            }, label = { Text(e.nome, maxLines = 1) }, leadingIcon = { SeloEq(e.tipo) })
        }
        if (eq != null) {
            if (eq.modulos.size > 1) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for (md in eq.modulos) FilterChip(selected = md.id == modId, onClick = { modId = md.id },
                                                  label = { Text(md.nome, maxLines = 1) })
            }
            val mod = eq.modulos.firstOrNull { it.id == modId }
            if (mod == null) Text("Este equipamento não tem portas.", color = MaterialTheme.colorScheme.onSurfaceVariant)
            else FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp),
                         verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for (p in mod.portas) {
                    val pode = p.ponta != origem && m.livre(p.ponta) && p.ponta !in saidas
                    Surface(onClick = { aoEscolher(p.ponta, qtd.toIntOrNull() ?: 1, rotulo.trim()) },
                            enabled = pode, shape = RoundedCornerShape(8.dp),
                            color = if (pode) MaterialTheme.colorScheme.surfaceVariant else MaterialTheme.colorScheme.background,
                            border = androidx.compose.foundation.BorderStroke(1.dp,
                                if (pode) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.outline.copy(alpha = 0.4f)),
                            modifier = Modifier.heightIn(min = 46.dp)) {
                        Row(Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                            verticalAlignment = Alignment.CenterVertically) {
                            if (p.corFibra != null) { Bolinha(p.corFibra, 12); Spacer(Modifier.width(6.dp)) }
                            Text(p.rotulo.removePrefix("Porta ").removePrefix("Fibra "), fontSize = 15.sp,
                                 color = if (pode) MaterialTheme.colorScheme.onSurface
                                         else MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.5f))
                        }
                    }
                }
            }
            Text(if ((qtd.toIntOrNull() ?: 1) > 1) "Toque na PRIMEIRA porta de destino: as ${qtd} ficam em sequência (1-1, 2-2...)."
                 else "Com contorno = livre; apagada = já em uso. Toque na porta para fundir.", fontSize = 12.sp,
                 color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

// ---------------- porta ocupada ----------------
@Composable
private fun DialogoPorta(m: Modelo, p: Ponta, rev: Int, aoFechar: () -> Unit,
                         aoPotencia: (Double?, Boolean) -> String?, aoCaminho: () -> Unit,
                         aoRotulo: (String, String) -> Unit, aoRemover: (String) -> Unit,
                         aoFundir: () -> Unit, aoIr: (Ponta) -> Unit) {
    val fusoes = remember(rev) { m.fusoesNa(p) }
    val rotulos = remember(rev) { mutableStateListOf(*fusoes.map { it.rotulo }.toTypedArray()) }
    AlertDialog(onDismissRequest = aoFechar,
        title = { Text(m.nomePonta(p), fontSize = 18.sp) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (fusoes.isEmpty()) Text("Porta livre.")
                fusoes.forEachIndexed { i, f ->
                    val outra = m.outraPonta(f, p)
                    Text("Fundida com", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(m.nomePonta(outra), fontSize = 15.sp, color = MaterialTheme.colorScheme.onSurface)
                    OutlinedTextField(rotulos.getOrElse(i) { "" }, { if (i < rotulos.size) rotulos[i] = it },
                                      singleLine = true, label = { Text("Rótulo") }, modifier = Modifier.fillMaxWidth())
                    Row {
                        TextButton(onClick = { aoIr(outra) }) { Text("Ver a outra ponta") }
                        Spacer(Modifier.weight(1f))
                        TextButton(onClick = { aoRemover(f.id) }) {
                            Text("Desfazer fusão", color = MaterialTheme.colorScheme.error)
                        }
                    }
                    if (i < fusoes.lastIndex) HorizontalDivider()
                }
                if (m.livre(p)) TextButton(onClick = aoFundir) { Text("Fundir com outra porta") }
                if (m.ehAtivo(p.eq)) {
                    var texto by remember(rev) { mutableStateOf(m.potencia(p)?.let { "%.1f".format(java.util.Locale.US, it).replace(".", ",") } ?: "") }
                    var erroPot by remember { mutableStateOf("") }
                    fun valor(): Double? = texto.trim().replace(",", ".").ifEmpty { null }?.toDoubleOrNull()
                    HorizontalDivider()
                    Text("Potência de saída (sinal)", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    OutlinedTextField(texto, { texto = it.filter { c -> c.isDigit() || c in "-+,." }.take(6) },
                                      singleLine = true, label = { Text("dBm (ex.: 5)") },
                                      placeholder = { Text("vazio = sem sinal") },
                                      keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Text),
                                      modifier = Modifier.fillMaxWidth())
                    if (erroPot.isNotEmpty()) Text(erroPot, color = MaterialTheme.colorScheme.error, fontSize = 12.sp)
                    Row {
                        TextButton(onClick = {
                            val v = valor()
                            erroPot = if (texto.isNotBlank() && v == null) "Número inválido." else aoPotencia(v, false) ?: ""
                        }) { Text("Aplicar") }
                        TextButton(onClick = {
                            val v = valor()
                            erroPot = if (texto.isNotBlank() && v == null) "Número inválido." else aoPotencia(v, true) ?: ""
                        }) { Text("Em toda a placa") }
                    }
                }
                TextButton(onClick = aoCaminho) { Text("Caminho do sinal") }
            }
        },
        confirmButton = { TextButton(onClick = {
            fusoes.forEachIndexed { i, f ->
                val r = rotulos.getOrElse(i) { f.rotulo }.trim()
                if (r != f.rotulo) aoRotulo(f.id, r)
            }
            aoFechar()
        }) { Text("OK") } })
}

// ---------------- novo equipamento ----------------
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun DialogoNovoEquipamento(tipos: List<String>, aoFechar: () -> Unit,
                                   existentes: List<String> = emptyList(),
                                   aoCriar: (String, String, Int, Int, String) -> String?) {
    var tipo by remember { mutableStateOf(tipos.first()) }
    // M0.18: nome ja sugerido ("Cabo 3"); acompanha o tipo ate a pessoa digitar outro
    var sugestao by remember { mutableStateOf(nomeSugerido(tipos.first(), existentes)) }
    var nome by remember { mutableStateOf(sugestao) }
    var qtd by remember { mutableStateOf("12") }
    var fpt by remember { mutableStateOf("12") }
    var splitter by remember { mutableStateOf("1x8") }
    var erro by remember { mutableStateOf("") }
    val rotuloQtd = when (tipo) {
        Modelo.CABO -> "Fibras"; Modelo.DIO -> "Portas"; Modelo.ACOMODADOR -> "Quantos splitters"; else -> null
    }
    AlertDialog(onDismissRequest = aoFechar,
        title = { Text("Novo equipamento") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    for (t in tipos) FilterChip(selected = t == tipo, onClick = {
                        tipo = t
                        if (nome.isBlank() || nome == sugestao) {
                            sugestao = nomeSugerido(t, existentes); nome = sugestao
                        }
                        qtd = when (t) { Modelo.CABO -> "12"; Modelo.DIO -> "24"; Modelo.ACOMODADOR -> "1"; else -> "0" }
                    }, label = { Text(Modelo.nomeTipo(t)) })
                }
                OutlinedTextField(nome, { nome = it }, singleLine = true, label = { Text("Nome") },
                                  placeholder = { Text(when (tipo) {
                                      Modelo.CABO -> "Ex.: Cabo 12FO Rua A"; Modelo.DIO -> "Ex.: DIO 01"
                                      Modelo.ACOMODADOR -> "Ex.: Acomodador 01"; else -> "Ex.: $tipo 01"
                                  }) }, modifier = Modifier.fillMaxWidth())
                if (rotuloQtd != null) Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedTextField(qtd, { qtd = it.filter(Char::isDigit).take(3) }, singleLine = true,
                                      label = { Text(rotuloQtd) },
                                      keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                                      modifier = Modifier.weight(1f))
                    if (tipo == Modelo.CABO)
                        OutlinedTextField(fpt, { fpt = it.filter(Char::isDigit).take(2) }, singleLine = true,
                                          label = { Text("Fibras/tubo") },
                                          keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                                          modifier = Modifier.weight(1f))
                }
                if (tipo == Modelo.ACOMODADOR) {
                    Text("Tipo de splitter", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    ChipsSplitter(splitter) { splitter = it }
                }
                if (tipo == "OLT") Text("Depois de criar, toque em + para colocar as placas.", fontSize = 12.sp,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (tipo == "SWITCH" || tipo == "RB") Text("Depois de criar, toque em + para colocar as portas.",
                                        fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (erro.isNotEmpty()) Text(erro, color = MaterialTheme.colorScheme.error)
            }
        },
        confirmButton = { TextButton(onClick = {
            erro = aoCriar(tipo, nome, qtd.toIntOrNull() ?: 0, fpt.toIntOrNull() ?: 12, splitter) ?: ""
        }) { Text("Criar") } },
        dismissButton = { TextButton(onClick = aoFechar) { Text("Cancelar") } })
}

/** chips do tipo de splitter: balanceados e, numa secao separada, os 1x2 desbalanceados */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ChipsSplitter(escolhido: String, aoEscolher: (String) -> Unit) {
    val (desbal, bal) = Modelo.SPLITTERS.keys.partition { it in Modelo.PERCENTUAIS_SPLITTER }
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            for (sp in bal) FilterChip(selected = sp == escolhido, onClick = { aoEscolher(sp) }, label = { Text(sp) })
        }
        Text("Desbalanceado (S1 = derivação, S2 = passagem)", fontSize = 12.sp,
             color = MaterialTheme.colorScheme.onSurfaceVariant)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            for (sp in desbal) FilterChip(selected = sp == escolhido, onClick = { aoEscolher(sp) },
                                          label = { Text(sp.removePrefix("1x2 ")) })
        }
        Modelo.PERCENTUAIS_SPLITTER[escolhido]?.let { (a, b) ->
            val (p1, p2) = PERDA_SPLITTER_DESBAL_DB[escolhido] ?: (0.0 to 0.0)
            fun db(v: Double) = String.format(java.util.Locale.US, "%.1f", v).replace('.', ',')
            Text("S1 = $a% (${db(p1)} dB)  ·  S2 = $b% (${db(p2)} dB)", fontSize = 12.sp,
                 color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun DialogoNovoModulo(tipoEq: String, aoFechar: () -> Unit, aoCriar: (String, Int) -> String?) {
    val opcoes: List<Pair<String, String>> = when (tipoEq) {
        Modelo.ACOMODADOR -> Modelo.SPLITTERS.keys.map { it to it }
        "OLT" -> Modelo.PLACAS_OLT.keys.map { it to it }
        else -> Modelo.GRUPAMENTOS.map { (k, v) -> k to v }
    }
    var escolha by remember { mutableStateOf(opcoes.first().first.let { if (tipoEq == Modelo.ACOMODADOR) "1x8" else it }) }
    var portas by remember { mutableStateOf("4") }
    var erro by remember { mutableStateOf("") }
    AlertDialog(onDismissRequest = aoFechar,
        title = { Text(when (tipoEq) { Modelo.ACOMODADOR -> "Novo splitter"; "OLT" -> "Nova placa"; else -> "Novas portas" }) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (tipoEq == Modelo.ACOMODADOR) ChipsSplitter(escolha) { escolha = it }
                else FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    for ((k, rot) in opcoes) FilterChip(selected = k == escolha, onClick = { escolha = k },
                                                        label = { Text(rot) })
                }
                if (tipoEq == "SWITCH" || tipoEq == "RB")
                    OutlinedTextField(portas, { portas = it.filter(Char::isDigit).take(3) }, singleLine = true,
                                      label = { Text("Quantidade de portas") },
                                      keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                if (erro.isNotEmpty()) Text(erro, color = MaterialTheme.colorScheme.error)
            }
        },
        confirmButton = { TextButton(onClick = { erro = aoCriar(escolha, portas.toIntOrNull() ?: 0) ?: "" }) { Text("Adicionar") } },
        dismissButton = { TextButton(onClick = aoFechar) { Text("Cancelar") } })
}

// ---------------- caminho do sinal ----------------
private class LinhaCaminho(val nivel: Int, val no: Modelo.NoSinal)

/** De onde vem o sinal ate esta porta e para onde ele segue a partir dela.
 *  Sem nenhuma OLT com potencia alcancando a porta, mostra so a perda. */
@Composable
private fun DialogoCaminho(m: Modelo, p: Ponta, rev: Int, aoFechar: () -> Unit) {
    val (titulo, linhas) = remember(rev, p) {
        // o no desta porta no caminho mais forte vindo de uma fonte
        var melhor: List<Modelo.NoSinal>? = null
        val pot = m.calcularPotencias()
        for ((fonte, dbm) in pot.fontes) {
            val raiz = m.rastrear(fonte, dbm)
            fun busca(no: Modelo.NoSinal, trilha: List<Modelo.NoSinal>) {
                val t = trilha + no
                val atual = melhor
                if (no.ponta == p && (atual == null || (no.potencia ?: -999.0) > (atual.last().potencia ?: -999.0)))
                    melhor = t
                no.filhos.forEach { busca(it, t) }
            }
            busca(raiz, emptyList())
        }
        val out = mutableListOf<LinhaCaminho>()
        fun descer(no: Modelo.NoSinal, nivel: Int) {
            if (out.size > 400) return
            out += LinhaCaminho(nivel, no)
            no.filhos.forEach { descer(it, nivel + 1) }
        }
        val trilha = melhor
        if (trilha != null) {
            trilha.dropLast(1).forEachIndexed { i, no -> out += LinhaCaminho(i, no) }
            descer(trilha.last(), trilha.size - 1)
            (if (trilha.size == 1) "Sinal saindo de ${m.nomePonta(p)}" else "Sinal até ${m.nomePonta(p)}") to out
        } else {
            descer(m.rastrear(p, null), 0)
            "Caminho a partir de ${m.nomePonta(p)} (sem sinal da OLT)" to out
        }
    }
    AlertDialog(onDismissRequest = aoFechar,
        title = { Text(titulo, fontSize = 17.sp) },
        text = {
            LazyColumn(Modifier.heightIn(max = 460.dp)) {
                items(linhas.size) { i ->
                    val l = linhas[i]
                    val no = l.no
                    val aqui = no.ponta == p
                    val ultimo = i == linhas.size - 1
                    val corTrilho = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.45f)
                    val corPonto = if (aqui) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
                    // degrau: bolinha + trilho fino ligando ao proximo
                    Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min)) {
                        Box(Modifier.width(22.dp).fillMaxHeight()) {
                            if (!ultimo) Box(Modifier.padding(start = 10.dp, top = 14.dp).width(1.dp).fillMaxHeight()
                                .background(corTrilho))
                            if (i > 0) Box(Modifier.padding(start = 10.dp).width(1.dp).height(8.dp).background(corTrilho))
                            Box(Modifier.padding(start = 6.dp, top = 6.dp).size(9.dp)
                                .background(if (aqui) corPonto else MaterialTheme.colorScheme.surfaceVariant, CircleShape)
                                .border(1.5.dp, corPonto, CircleShape))
                        }
                        Column(Modifier.weight(1f).padding(bottom = 12.dp)) {
                            Text(no.nome, fontSize = 13.sp, fontWeight = if (aqui) FontWeight.SemiBold else FontWeight.Normal,
                                 color = MaterialTheme.colorScheme.onSurface)
                            val via = when (no.via) {
                                "fusao" -> "fusão" + if (no.rotulo.isNotEmpty()) " ${no.rotulo}" else ""
                                "dio" -> "conector do DIO"
                                "cabo" -> "pelo cabo"
                                "splitter" -> "splitter ${no.rotulo}"
                                else -> "início"
                            }
                            Text(via + if (no.perda > 0) "  ·  -%.2f dB".format(java.util.Locale.US, no.perda).replace(".", ",") else "",
                                 fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        val v = no.potencia
                        Text(if (v != null) formatarDbm(v) else "-%.2f dB".format(java.util.Locale.US, no.perdaAcum).replace(".", ","),
                             fontSize = 13.sp, style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"), modifier = Modifier.padding(start = 8.dp),
                             color = if (v != null) corNivel(v) else MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                item {
                    Text("Perdas de referência: fusão 0,1 dB, conector 0,5 dB, splitter 1x2 3,5 / 1x4 7,2 / " +
                         "1x8 10,5 / 1x16 13,7 dB. Sem a perda do cabo (metragem).", fontSize = 11.sp,
                         color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 8.dp))
                }
            }
        },
        confirmButton = { TextButton(onClick = aoFechar) { Text("Fechar") } })
}

/** M0.18: "Cabo 3", "DIO 2"... o proximo numero livre do tipo (igual ao PC) */
fun nomeSugerido(tipo: String, existentes: List<String>): String {
    val base = when (tipo) { Modelo.CABO -> "Cabo"; Modelo.DIO -> "DIO"; Modelo.ACOMODADOR -> "Acomodador"; else -> tipo }
    val usados = existentes.map { it.trim().lowercase() }.toSet()
    var i = 1
    while ("$base $i".lowercase() in usados) i++
    return "$base $i"
}
