package com.waspfiber.app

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
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.Logout
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.ChevronRight
import androidx.compose.material.icons.outlined.Hub
import androidx.compose.material.icons.outlined.LocationCity
import androidx.compose.material.icons.outlined.Refresh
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
import androidx.compose.material.icons.outlined.Map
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

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = { Column {
            TopAppBar(
                title = { MarcaWaspFiber() },
                actions = {
                    IconButton(onClick = aoMapas) {
                        Icon(Icons.Outlined.Map, "Mapa sem internet")
                    }
                    IconButton(onClick = { cidades = null; recarregar++ }) {
                        Icon(Icons.Outlined.Refresh, "Atualizar")
                    }
                    IconButton(onClick = { confirmarSair = true }) {
                        Icon(Icons.AutoMirrored.Outlined.Logout, "Sair")
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
            val conta = listOfNotNull(sessao?.empresaNome, sessao?.nome).filter { it.isNotBlank() }
            if (conta.isNotEmpty()) Text(conta.joinToString("  ·  "), maxLines = 1,
                overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface)
                    .padding(start = 20.dp, end = 20.dp, bottom = 8.dp))
            val abas = listOf(CATEGORIA_CIDADE to "Cidades", CATEGORIA_BACKBONE to "Backbone")
            TabRow(selectedTabIndex = abas.indexOfFirst { it.first == aba },
                   containerColor = MaterialTheme.colorScheme.surface) {
                for ((chave, nome) in abas) {
                    val n = cidades?.count { it.categoria == chave }
                    Tab(selected = aba == chave,
                        onClick = { aba = chave; prefs.edit().putString("ultima_aba", chave).apply() },
                        selectedContentColor = MaterialTheme.colorScheme.primary,
                        unselectedContentColor = MaterialTheme.colorScheme.onSurfaceVariant,
                        text = { Text(if (n == null) nome else "$nome   $n") })
                }
            }
            FaixaOffline()
        } },
        floatingActionButton = {
            ExtendedFloatingActionButton(onClick = { novaCidade = true },
                                         containerColor = MaterialTheme.colorScheme.primary,
                                         contentColor = MaterialTheme.colorScheme.onPrimary,
                                         shape = MaterialTheme.shapes.medium,
                                         icon = { Icon(Icons.Outlined.Add, null) },
                                         text = { Text(if (eBackbone) "Novo backbone" else "Nova cidade") })
        },
    ) { pad ->
        Box(Modifier.fillMaxSize().padding(pad)) {
            when {
                erro.isNotEmpty() -> Column(Modifier.align(Alignment.Center).padding(24.dp),
                                            horizontalAlignment = Alignment.CenterHorizontally) {
                    Text(erro, color = MaterialTheme.colorScheme.error)
                    TextButton(onClick = { recarregar++ }) { Text("Tentar de novo") }
                }
                cidades == null -> CircularProgressIndicator(Modifier.align(Alignment.Center))
                cidades!!.none { it.categoria == aba } -> Column(Modifier.align(Alignment.Center).padding(32.dp),
                                              horizontalAlignment = Alignment.CenterHorizontally) {
                    Icon(if (eBackbone) Icons.Outlined.Hub else Icons.Outlined.LocationCity, null,
                         Modifier.size(36.dp), tint = MaterialTheme.colorScheme.primary)
                    Spacer(Modifier.size(12.dp))
                    Text(if (eBackbone) "Nenhum backbone ainda" else "Nenhuma cidade ainda",
                         style = MaterialTheme.typography.titleLarge)
                    Text(if (eBackbone) "Toque em Novo backbone pra começar." else "Toque em Nova cidade pra começar.",
                         color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                else -> {
                    val lista = cidades.orEmpty().filter { it.categoria == aba }
                    LazyColumn(Modifier.fillMaxSize(), contentPadding =
                        androidx.compose.foundation.layout.PaddingValues(16.dp, 16.dp, 16.dp, 96.dp)) {
                        if (MapaOffline.instalados.isEmpty()) item {
                            Card(onClick = aoMapas, modifier = Modifier.fillMaxWidth().padding(bottom = 14.dp),
                                 colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer,
                                                                 contentColor = MaterialTheme.colorScheme.onPrimaryContainer)) {
                                Row(Modifier.padding(horizontal = 16.dp, vertical = 13.dp),
                                    verticalAlignment = Alignment.CenterVertically) {
                                    Icon(Icons.Outlined.Map, null, Modifier.size(21.dp))
                                    Spacer(Modifier.width(14.dp))
                                    Column(Modifier.weight(1f)) {
                                        Text("Baixar mapa offline", style = MaterialTheme.typography.titleSmall)
                                        Text("Para consultar as ruas sem internet.", style = MaterialTheme.typography.bodySmall)
                                    }
                                    Icon(Icons.Outlined.ChevronRight, null)
                                }
                            }
                        }
                        itemsIndexed(lista, key = { _, cidade -> cidade.id }) { i, cidade ->
                            val topo = if (i == 0) 16.dp else 0.dp
                            val base = if (i == lista.lastIndex) 16.dp else 0.dp
                            Card(onClick = { aoAbrir(cidade) }, modifier = Modifier.fillMaxWidth(),
                                 colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                                 shape = RoundedCornerShape(topo, topo, base, base)) {
                                Row(Modifier.padding(horizontal = 16.dp, vertical = 16.dp),
                                    verticalAlignment = Alignment.CenterVertically) {
                                    Box(Modifier.size(40.dp).background(MaterialTheme.colorScheme.surfaceVariant,
                                        MaterialTheme.shapes.small), contentAlignment = Alignment.Center) {
                                        Icon(if (cidade.backbone) Icons.Outlined.Hub else Icons.Outlined.LocationCity,
                                             null, Modifier.size(22.dp), tint = MaterialTheme.colorScheme.primary)
                                    }
                                    Spacer(Modifier.width(14.dp))
                                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                        Text(cidade.titulo, style = MaterialTheme.typography.titleMedium)
                                        Text(quantos(cidade.diagramas, "local", "locais"),
                                             color = MaterialTheme.colorScheme.onSurfaceVariant,
                                             style = MaterialTheme.typography.bodySmall)
                                    }
                                    Icon(Icons.Outlined.ChevronRight, null,
                                         tint = MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                                if (i < lista.lastIndex) HorizontalDivider(Modifier.padding(start = 70.dp),
                                    color = MaterialTheme.colorScheme.outlineVariant)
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
                TextButton(onClick = {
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
            TextButton(enabled = nome.isNotBlank() && !criando, onClick = {
                criando = true
                escopo.launch { erro = aoCriar(nome.trim()); criando = false }
            }) { Text(if (criando) "Criando..." else "Criar") }
        },
        dismissButton = { TextButton(enabled = !criando, onClick = aoCancelar) { Text("Cancelar") } },
    )
}
