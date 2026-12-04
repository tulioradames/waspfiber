package com.waspfiber.app

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.lazy.items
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
import androidx.compose.ui.graphics.Color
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
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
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
                title = {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Image(painterResource(R.mipmap.ic_launcher), null, Modifier.size(26.dp))
                        Spacer(Modifier.width(8.dp))
                        Column {
                        Text("WaspFiber", style = MaterialTheme.typography.titleMedium,
                             fontWeight = FontWeight.SemiBold)
                        Text("${sessao?.empresaNome ?: ""}  ·  ${sessao?.nome ?: ""}",
                             fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                },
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
            val abas = listOf(CATEGORIA_CIDADE to "Cidades", CATEGORIA_BACKBONE to "Backbone")
            TabRow(selectedTabIndex = abas.indexOfFirst { it.first == aba },
                   containerColor = MaterialTheme.colorScheme.surface) {
                for ((chave, nome) in abas) {
                    val n = cidades?.count { it.categoria == chave }
                    Tab(selected = aba == chave,
                        onClick = { aba = chave; prefs.edit().putString("ultima_aba", chave).apply() },
                        selectedContentColor = MaterialTheme.colorScheme.primary,
                        unselectedContentColor = MaterialTheme.colorScheme.onSurfaceVariant,
                        text = { Text(if (n == null) nome else "$nome ($n)") })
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
                    Text(if (eBackbone) "Nenhum backbone ainda" else "Nenhuma cidade ainda", fontSize = 18.sp)
                    Text(if (eBackbone) "Toque em Novo backbone pra começar." else "Toque em Nova cidade pra começar.",
                         color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                else -> { val lista = cidades.orEmpty().filter { it.categoria == aba }; LazyColumn(Modifier.fillMaxSize(), contentPadding =
                    androidx.compose.foundation.layout.PaddingValues(16.dp, 16.dp, 16.dp, 96.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    item {
                        Row(
                            Modifier.fillMaxWidth().padding(bottom = 4.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(if (eBackbone) "Backbone" else "Cidades", style = MaterialTheme.typography.headlineSmall,
                                 fontWeight = FontWeight.SemiBold)
                            Text(if (eBackbone) quantos(lista.size, "backbone", "backbones")
                                 else quantos(lista.size, "cidade", "cidades"),
                                 style = MaterialTheme.typography.labelMedium,
                                 color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                    if (MapaOffline.instalados.isEmpty()) item {
                        // empurrao pro tecnico: sem o mapa baixado, sem internet nao tem ruas
                        Card(onClick = aoMapas, colors = CardDefaults.cardColors(containerColor = Color(0xFFF2B84B).copy(alpha = 0.14f),
                                                                                  contentColor = MaterialTheme.colorScheme.onSurface),
                             modifier = Modifier.fillMaxWidth().padding(vertical = 5.dp)) {
                            Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                                Icon(Icons.Outlined.Map, null, tint = Color(0xFFF2B84B))
                                Spacer(Modifier.width(12.dp))
                                Column(Modifier.weight(1f)) {
                                    Text("Baixe o mapa para usar sem internet", fontSize = 15.sp)
                                    Text("Uma vez só, de preferência no Wi-Fi.", fontSize = 12.sp,
                                         color = MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                            }
                        }
                    }
                    items(lista, key = { it.id }) { cidade ->
                        Card(onClick = { aoAbrir(cidade) },
                             colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface,
                                                              contentColor = MaterialTheme.colorScheme.onSurface),
                             border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                             modifier = Modifier.fillMaxWidth()) {
                            Row(Modifier.padding(horizontal = 14.dp, vertical = 14.dp),
                                verticalAlignment = Alignment.CenterVertically) {
                                Icon(if (cidade.backbone) Icons.Outlined.Hub else Icons.Outlined.LocationCity, null,
                                     tint = MaterialTheme.colorScheme.primary)
                                Spacer(Modifier.width(14.dp))
                                Column(Modifier.weight(1f)) {
                                    Text(cidade.titulo, style = MaterialTheme.typography.titleMedium,
                                         fontWeight = FontWeight.Medium)
                                    Text(quantos(cidade.diagramas, "local", "locais"),
                                         color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
                                }
                                Icon(Icons.Outlined.ChevronRight, null,
                                     tint = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        }
                    }
                } }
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
