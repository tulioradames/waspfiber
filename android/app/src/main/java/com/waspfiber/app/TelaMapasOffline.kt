package com.waspfiber.app

import androidx.compose.material3.OutlinedCard
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** Baixar (uma vez), atualizar ou apagar o mapa de ruas que funciona sem internet. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TelaMapasOffline(aoVoltar: () -> Unit, tratar: (ErroServidor) -> String) {
    val ctx = LocalContext.current
    var mapas by remember { mutableStateOf<List<MapaRemoto>?>(null) }
    var aviso by remember { mutableStateOf("") }
    var recarregar by remember { mutableIntStateOf(0) }
    var confirmar4g by remember { mutableStateOf<MapaRemoto?>(null) }
    var apagar by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(recarregar) {
        aviso = ""
        try { mapas = Api.mapas() } catch (e: ErroServidor) {
            aviso = if (e.semConexao) "Sem internet agora. Os mapas já baixados continuam funcionando." else tratar(e)
            mapas = emptyList()
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            BarraTopoWeb(
                navigationIcon = { IconButton(onClick = aoVoltar) { Icon(IconesWasp.arrowLeft, "Voltar") } },
                title = { Text("Mapa sem internet") },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(16.dp),
               verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("O mapa de ruas fica guardado no celular e funciona em qualquer lugar, sem sinal. " +
                 "Baixe uma vez (de preferência no Wi-Fi). O satélite continua precisando de internet.",
                 fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (aviso.isNotEmpty()) Text(aviso, color = MaterialTheme.colorScheme.tertiary, fontSize = 13.sp)
            val lista = mapas
            // os que estao no celular mesmo sem a lista do servidor (sem internet)
            val todos = (lista.orEmpty().map { it.id } + MapaOffline.instalados.keys).distinct()
            if (lista == null) Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
            else if (todos.isEmpty()) Text("Nenhum mapa disponível no servidor ainda.")
            for (id in todos) {
                val remoto = lista?.firstOrNull { it.id == id }
                val local = MapaOffline.instalados[id]
                val baixandoEste = MapaOffline.baixando == id
                OutlinedCard(Modifier.fillMaxWidth(), colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface,
                                                      contentColor = MaterialTheme.colorScheme.onSurface)) {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(remoto?.titulo ?: id.replaceFirstChar { it.uppercase() }, fontSize = 18.sp)
                        if (!remoto?.descricao.isNullOrEmpty()) Text(remoto!!.descricao, fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                        val estado = when {
                            baixandoEste -> "Baixando... %.0f%%".format(MapaOffline.progresso * 100)
                            local == null -> "Não baixado" + (remoto?.let { "  •  ${formatarBytes(it.bytes)}" } ?: "")
                            remoto != null && remoto.versao != local -> "Tem versão nova (${remoto.versao})  •  ${formatarBytes(remoto.bytes)}"
                            else -> "Baixado - funciona sem internet  •  versão $local"
                        }
                        Text(estado, fontSize = 13.sp, color = when {
                            local != null && (remoto == null || remoto.versao == local) -> MaterialTheme.colorScheme.secondary
                            else -> MaterialTheme.colorScheme.onSurfaceVariant })
                        if (baixandoEste) {
                            LinearProgressIndicator(progress = { MapaOffline.progresso }, modifier = Modifier.fillMaxWidth())
                            TextButton(onClick = { MapaOffline.cancelar() }) { Text("Pausar") }
                        } else if (MapaOffline.erro.isNotEmpty() && MapaOffline.erroId == id) {
                            Text(MapaOffline.erro, fontSize = 12.sp, color = MaterialTheme.colorScheme.error)
                        }
                        Spacer(Modifier.height(4.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            if (remoto != null && !baixandoEste && (local == null || remoto.versao != local)) {
                                val parte = MapaOffline.bytesParte(ctx, id)
                                Button(shape = MaterialTheme.shapes.extraSmall, onClick = {
                                    if (MapaOffline.noWifi(ctx)) MapaOffline.baixar(ctx, remoto) else confirmar4g = remoto
                                }, enabled = MapaOffline.baixando == null) {
                                    Text(when { parte > 0 -> "Continuar"; local == null -> "Baixar"; else -> "Atualizar" })
                                }
                            }
                            if (local != null && !baixandoEste) OutlinedButton(shape = MaterialTheme.shapes.extraSmall, onClick = { apagar = id }) { Text("Apagar") }
                        }
                    }
                }
            }
            TextButton(onClick = { mapas = null; recarregar++ }) { Text("Atualizar a lista") }
            Text("Mapa: © colaboradores do OpenStreetMap (ODbL).", fontSize = 11.sp,
                 color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }

    confirmar4g?.let { m ->
        AlertDialog(onDismissRequest = { confirmar4g = null },
            title = { Text("Você não está no Wi-Fi") },
            text = { Text("O mapa ${m.titulo} tem ${formatarBytes(m.bytes)}. Baixar pelos dados móveis assim mesmo?") },
            confirmButton = { Button(shape = MaterialTheme.shapes.extraSmall, onClick = { confirmar4g = null; MapaOffline.baixar(ctx, m) }) { Text("Baixar") } },
            dismissButton = { TextButton(onClick = { confirmar4g = null }) { Text("Esperar o Wi-Fi") } })
    }
    apagar?.let { id ->
        AlertDialog(onDismissRequest = { apagar = null },
            title = { Text("Apagar o mapa do celular?") },
            text = { Text("Libera ${formatarBytes(MapaOffline.bytesNoCelular(ctx, id))}. Sem ele, o mapa de ruas só aparece com internet.") },
            confirmButton = { Button(shape = MaterialTheme.shapes.extraSmall, colors = androidx.compose.material3.ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error), onClick = { apagar = null; MapaOffline.apagar(ctx, id) }) {
                Text("Apagar") } },
            dismissButton = { TextButton(onClick = { apagar = null }) { Text("Cancelar") } })
    }
}

/**
 * M0.11: primeira vez com internet e sem o mapa no celular. O app fica nesta
 * tela ate o mapa de ruas chegar a 100% (se a rede cair, continua de onde parou).
 */
@Composable
fun TelaBaixarMapa(m: MapaRemoto) {
    val ctx = LocalContext.current
    val view = androidx.compose.ui.platform.LocalView.current
    val baixando = MapaOffline.baixando == m.id
    // tela ligada enquanto baixa; voltar nao sai daqui
    androidx.compose.runtime.DisposableEffect(baixando) {
        view.keepScreenOn = baixando
        onDispose { view.keepScreenOn = false }
    }
    androidx.activity.compose.BackHandler(enabled = true) {}
    val parte = if (baixando) 0L else MapaOffline.bytesParte(ctx, m.id)
    val feito = if (baixando) (MapaOffline.progresso * m.bytes).toLong() else parte

    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).padding(28.dp),
           verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
        Icon(IconesWasp.map, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(64.dp))
        Spacer(Modifier.height(16.dp))
        Text("Baixar o mapa de ruas", fontSize = 24.sp, color = MaterialTheme.colorScheme.onBackground)
        Spacer(Modifier.height(8.dp))
        Text("Para trabalhar sem internet, o mapa ${m.titulo} (${formatarBytes(m.bytes)}) fica guardado no celular. " +
             "Baixe agora, uma vez só: o app libera quando chegar a 100%.",
             fontSize = 14.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
             textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        Spacer(Modifier.height(24.dp))
        if (baixando || parte > 0) {
            val p = if (baixando) MapaOffline.progresso else parte.toFloat() / m.bytes.coerceAtLeast(1)
            LinearProgressIndicator(progress = { p }, modifier = Modifier.fillMaxWidth().height(8.dp))
            Spacer(Modifier.height(8.dp))
            Text("%.0f%%   •   %s de %s".format(p * 100, formatarBytes(feito), formatarBytes(m.bytes)), fontSize = 15.sp,
                 color = MaterialTheme.colorScheme.onBackground)
            Spacer(Modifier.height(16.dp))
        }
        if (!baixando && MapaOffline.erro.isNotEmpty()) {
            Text(MapaOffline.erro, fontSize = 13.sp, color = MaterialTheme.colorScheme.error,
                 textAlign = androidx.compose.ui.text.style.TextAlign.Center)
            Spacer(Modifier.height(12.dp))
        }
        if (baixando) {
            Text("Pode deixar o celular parado. Não feche o app.", fontSize = 13.sp,
                 color = MaterialTheme.colorScheme.onSurfaceVariant)
        } else {
            if (!MapaOffline.noWifi(ctx)) {
                Text("Você está nos dados móveis: de preferência, conecte no Wi-Fi.", fontSize = 13.sp,
                     color = MaterialTheme.colorScheme.tertiary, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
                Spacer(Modifier.height(12.dp))
            }
            Button(shape = MaterialTheme.shapes.extraSmall, onClick = { MapaOffline.baixar(ctx, m) }, modifier = Modifier.fillMaxWidth().height(52.dp)) {
                Text(if (parte > 0) "Continuar o download" else "Baixar o mapa", fontSize = 16.sp)
            }
        }
        Spacer(Modifier.height(20.dp))
        Text("Mapa: © colaboradores do OpenStreetMap (ODbL).", fontSize = 11.sp,
             color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
