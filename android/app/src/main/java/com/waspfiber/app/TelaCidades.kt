package com.waspfiber.app

import androidx.compose.material3.Button
import androidx.compose.foundation.layout.offset
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.draw.clip
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.background
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TelaCidades(sessao: Sessao?, aoAbrir: (Cidade) -> Unit, aoMapas: () -> Unit, aoSair: () -> Unit,
                tratar: (ErroServidor) -> String) {
    val escopo = rememberCoroutineScope()
    var cidades by remember { mutableStateOf<List<Cidade>?>(null) }
    var erro by remember { mutableStateOf("") }
    var recarregar by remember { mutableStateOf(0) }
    var novaCidade by remember { mutableStateOf(false) }
    var confirmarSair by remember { mutableStateOf(false) }
    // B0.85/M0.34: abas Cidades | Backbone (lembra a ultima aberta)
    val ctx = LocalContext.current
    val prefs = remember { ctx.getSharedPreferences("waspfiber", android.content.Context.MODE_PRIVATE) }
    var aba by remember { mutableStateOf(categoriaDe(prefs.getString("ultima_aba", CATEGORIA_CIDADE))) }
    val eBackbone = aba == CATEGORIA_BACKBONE

    LaunchedEffect(recarregar) {
        erro = ""
        try { cidades = Repo.cidades() } catch (e: ErroServidor) { erro = tratar(e) }
    }

    // W1.0: a mesma tela de inicio da web (web/js/telas/inicio/cidades.mjs): topo branco com a
    // marca e a empresa, abas em pilula, busca, a lista num cartao so e o credito no rodape
    var busca by remember { mutableStateOf("") }
    val c = MaterialTheme.colorScheme
    Scaffold(
        containerColor = c.background,
        topBar = { Column {
            TopoWeb(titulo = { MarcaWaspFiber() }, acoes = {
                BotaoIconeWeb(IconesWasp.map, "Mapa sem internet", aoMapas)
                BotaoIconeWeb(IconesWasp.refreshCw, "Atualizar", { cidades = null; recarregar++ })
                BotaoIconeWeb(IconesWasp.logOut, "Sair", { confirmarSair = true })
            })
            val conta = listOfNotNull(sessao?.empresaNome, sessao?.nome).filter { it.isNotBlank() }
            if (conta.isNotEmpty()) Row(Modifier.fillMaxWidth().background(c.surface)
                    .padding(horizontal = 16.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(IconesWasp.building, null, Modifier.size(15.dp), tint = c.onSurfaceVariant)
                Spacer(Modifier.width(7.dp))
                Text(conta.joinToString("  ·  "), maxLines = 1, overflow = TextOverflow.Ellipsis,
                     fontSize = 13.sp, color = c.onSurfaceVariant)
            }
            if (conta.isNotEmpty()) HorizontalDivider(color = c.outlineVariant)
            FaixaOffline()
        } },
        bottomBar = { RodapeWeb() },
        floatingActionButton = {
            ExtendedFloatingActionButton(onClick = { novaCidade = true },
                                         containerColor = c.primary, contentColor = c.onPrimary,
                                         shape = MaterialTheme.shapes.small,
                                         icon = { Icon(IconesWasp.plus, null, Modifier.size(18.dp)) },
                                         text = { Text(if (eBackbone) "Novo backbone" else "Nova cidade",
                                                       fontWeight = FontWeight.SemiBold) })
        },
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            val abas = listOf(CATEGORIA_CIDADE to "Cidades", CATEGORIA_BACKBONE to "Backbone")
            AbasWeb(abas.map { (chave, nome) ->
                        Triple(nome, if (chave == CATEGORIA_BACKBONE) IconesWasp.network else IconesWasp.building2,
                               cidades?.count { it.categoria == chave }?.takeIf { it > 0 }) },
                    abas.indexOfFirst { it.first == aba },
                    { i -> aba = abas[i].first; prefs.edit().putString("ultima_aba", aba).apply() },
                    Modifier.padding(start = 16.dp, end = 16.dp, top = 14.dp))
            BuscaWeb(busca, { busca = it }, "Procurar…",
                     Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 12.dp))
        Box(Modifier.fillMaxSize()) {
            when {
                erro.isNotEmpty() -> Column(Modifier.align(Alignment.Center).padding(24.dp),
                                            horizontalAlignment = Alignment.CenterHorizontally) {
                    Icon(IconesWasp.cloudOff, null, Modifier.size(28.dp), tint = c.onSurfaceVariant)
                    Spacer(Modifier.size(10.dp))
                    Text(erro, color = c.error)
                    Spacer(Modifier.size(12.dp))
                    BotaoSecundario("Tentar de novo", { recarregar++ }, icone = IconesWasp.refreshCw)
                }
                cidades == null -> Row(Modifier.align(Alignment.Center), verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                    Spacer(Modifier.width(10.dp))
                    Text("Carregando…", color = c.onSurfaceVariant)
                }
                cidades!!.none { it.categoria == aba } -> Column(Modifier.align(Alignment.Center).padding(32.dp),
                                              horizontalAlignment = Alignment.CenterHorizontally) {
                    BlocoIcone(if (eBackbone) IconesWasp.network else IconesWasp.building2, tamanho = 52)
                    Spacer(Modifier.size(14.dp))
                    Text(if (eBackbone) "Nenhum backbone ainda" else "Comece cadastrando uma cidade",
                         style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.SemiBold))
                    Spacer(Modifier.size(4.dp))
                    Text(if (eBackbone) "O backbone guarda os diagramas da rede que liga as cidades."
                         else "Cada cidade guarda os diagramas dos POPs, caixas e equipamentos.",
                         color = c.onSurfaceVariant, textAlign = TextAlign.Center)
                }
                else -> {
                    val termo = busca.trim().lowercase()
                    val lista = cidades.orEmpty().filter { it.categoria == aba &&
                        (termo.isEmpty() || termo in it.titulo.lowercase()) }
                    LazyColumn(Modifier.fillMaxSize(), contentPadding =
                        androidx.compose.foundation.layout.PaddingValues(16.dp, 12.dp, 16.dp, 96.dp)) {
                        if (MapaOffline.instalados.isEmpty()) item {
                            CartaoWeb(Modifier.padding(bottom = 12.dp), aoTocar = aoMapas, selecionado = true) {
                                Row(Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                                    verticalAlignment = Alignment.CenterVertically) {
                                    Icon(IconesWasp.map, null, Modifier.size(19.dp), tint = c.primary)
                                    Spacer(Modifier.width(12.dp))
                                    Column(Modifier.weight(1f)) {
                                        Text("Baixar mapa offline", fontWeight = FontWeight.SemiBold, fontSize = 14.5.sp,
                                             color = c.onPrimaryContainer)
                                        Text("Para consultar as ruas sem internet.", fontSize = 13.sp,
                                             color = c.onSurfaceVariant)
                                    }
                                    Icon(IconesWasp.chevronRight, null, Modifier.size(16.dp), tint = c.onSurfaceVariant)
                                }
                            }
                        }
                        if (lista.isEmpty()) item {
                            Text("Nada encontrado com \"${busca.trim()}\".", color = c.onSurfaceVariant,
                                 modifier = Modifier.padding(vertical = 24.dp).fillMaxWidth(), textAlign = TextAlign.Center)
                        }
                        itemsIndexed(lista, key = { _, cidade -> cidade.id }) { i, cidade ->
                            // um cartao so com linhas separadas (.lista-grupos da web)
                            val topo = if (i == 0) 8.dp else 0.dp
                            val base = if (i == lista.lastIndex) 8.dp else 0.dp
                            val forma = RoundedCornerShape(topo, topo, base, base)
                            Column(Modifier.fillMaxWidth().offset(y = (-i).dp).clip(forma).background(c.surface, forma)
                                    .border(1.dp, c.outlineVariant, forma).clickable { aoAbrir(cidade) }) {
                                Row(Modifier.padding(start = 14.dp, end = 10.dp, top = 12.dp, bottom = 12.dp),
                                    verticalAlignment = Alignment.CenterVertically) {
                                    BlocoIcone(if (cidade.backbone) IconesWasp.network else IconesWasp.building2)
                                    Spacer(Modifier.width(14.dp))
                                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                        Text(cidade.titulo, fontWeight = FontWeight.SemiBold,
                                             fontSize = 15.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                        Text(quantos(cidade.diagramas, "item no mapa", "itens no mapa"),
                                             color = c.onSurfaceVariant, fontSize = 13.sp)
                                    }
                                    if (cidade.uf.isNotBlank() && !cidade.titulo.endsWith(cidade.uf)) Text(cidade.uf, fontSize = 12.5.sp, color = c.onSurfaceVariant,
                                        modifier = Modifier.background(c.background, RoundedCornerShape(12.dp))
                                            .padding(horizontal = 9.dp, vertical = 3.dp))
                                    Spacer(Modifier.width(6.dp))
                                    Icon(IconesWasp.chevronRight, null, Modifier.size(16.dp), tint = c.onSurfaceVariant)
                                }
                            }
                        }
                    }
                }
            }
        }
        }
    }

    if (novaCidade && eBackbone) {
        DialogoNovoBackbone(aoCancelar = { novaCidade = false }) { nome ->
            try {
                val c = Repo.criarCidade(nome, "", CATEGORIA_BACKBONE)
                novaCidade = false
                aoAbrir(c)
                ""
            } catch (e: ErroServidor) { tratar(e) }
        }
    } else if (novaCidade) {
        DialogoNovaCidade(aoCancelar = { novaCidade = false }) { nome, uf ->
            try {
                val c = Repo.criarCidade(nome, uf)
                novaCidade = false
                aoAbrir(c)          // abre no mapa, ja na cidade escolhida
                ""
            } catch (e: ErroServidor) { tratar(e) }
        }
    }
    if (confirmarSair) {
        AlertDialog(
            onDismissRequest = { confirmarSair = false },
            title = { Text("Sair") },
            text = { Text("Sair da conta ${sessao?.email ?: ""}?") },
            confirmButton = {
                Button(shape = MaterialTheme.shapes.extraSmall, onClick = {
                    confirmarSair = false
                    escopo.launch { Api.sair(); aoSair() }
                }) { Text("Sair") }
            },
            dismissButton = { TextButton(onClick = { confirmarSair = false }) { Text("Cancelar") } },
        )
    }
}

@Composable
internal fun Carregando() = Box(Modifier.fillMaxSize()) {
    CircularProgressIndicator(Modifier.align(Alignment.Center).size(36.dp))
}

internal fun Modifier.tocavel(acao: () -> Unit) = this.clickable(onClick = acao)

/** as 27 UFs (sem internet o servidor nao confere: o app confere) */
val UFS = setOf("AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB",
                "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO")

/** Novo backbone (M0.34): trecho entre cidades, so pede o nome (sem estado/municipio) */
@Composable
fun DialogoNovoBackbone(aoCancelar: () -> Unit, aoCriar: suspend (nome: String) -> String) {
    val escopo = rememberCoroutineScope()
    var nome by remember { mutableStateOf("") }
    var erro by remember { mutableStateOf("") }
    var criando by remember { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = { if (!criando) aoCancelar() },
        title = { Text("Novo backbone") },
        text = {
            Column {
                Text("Ex.: Backbone Campina Grande - João Pessoa", fontSize = 13.sp,
                     color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.size(8.dp))
                OutlinedTextField(nome, { nome = it; erro = "" }, singleLine = true,
                                  label = { Text("Nome do backbone") }, modifier = Modifier.fillMaxWidth())
                if (erro.isNotEmpty()) Text(erro, color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
            }
        },
        confirmButton = {
            Button(shape = MaterialTheme.shapes.extraSmall, enabled = nome.isNotBlank() && !criando, onClick = {
                criando = true
                escopo.launch { erro = aoCriar(nome.trim()); criando = false }
            }) { Text(if (criando) "Criando..." else "Criar") }
        },
        dismissButton = { TextButton(enabled = !criando, onClick = aoCancelar) { Text("Cancelar") } },
    )
}
