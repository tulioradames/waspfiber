package com.waspfiber.app

import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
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
import androidx.compose.ui.graphics.Color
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
            aviso = if (e.semConexao) "Sem internet agora. Os mapas ja baixados continuam funcionando." else tratar(e)
            mapas = emptyList()
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                navigationIcon = { IconButton(onClick = aoVoltar) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Voltar") } },
                title = { Text("Mapa sem internet", fontSize = 19.sp) },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(16.dp),
               verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("O mapa de ruas fica guardado no celular e funciona em qualquer lugar, sem sinal. " +
                 "Baixe uma vez (de preferencia no Wi-Fi). O satelite continua precisando de internet.",
                 fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (aviso.isNotEmpty()) Text(aviso, color = Color(0xFFF2B84B), fontSize = 13.sp)
            val lista = mapas
            // os que estao no celular mesmo sem a lista do servidor (sem internet)
            val todos = (lista.orEmpty().map { it.id } + MapaOffline.instalados.keys).distinct()
            if (lista == null) Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
            else if (todos.isEmpty()) Text("Nenhum mapa disponivel no servidor ainda.")
            for (id in todos) {
                val remoto = lista?.firstOrNull { it.id == id }
                val local = MapaOffline.instalados[id]
                val baixandoEste = MapaOffline.baixando == id
                Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant,
                                                      contentColor = MaterialTheme.colorScheme.onSurface)) {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(remoto?.titulo ?: id.replaceFirstChar { it.uppercase() }, fontSize = 18.sp)
                        if (!remoto?.descricao.isNullOrEmpty()) Text(remoto!!.descricao, fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                        val estado = when {
                            baixandoEste -> "Baixando... %.0f%%".format(MapaOffline.progresso * 100)
                            local == null -> "Nao baixado" + (remoto?.let { "  •  ${formatarBytes(it.bytes)}" } ?: "")
                            remoto != null && remoto.versao != local -> "Tem versao nova (${remoto.versao})  •  ${formatarBytes(remoto.bytes)}"
                            else -> "Baixado - funciona sem internet  •  versao $local"
                        }
                        Text(estado, fontSize = 13.sp, color = when {
                            local != null && (remoto == null || remoto.versao == local) -> Color(0xFF5AD18A)
                            else -> MaterialTheme.colorScheme.onSurfaceVariant })
                        if (baixandoEste) {
                            LinearProgressIndicator(progress = { MapaOffline.progresso }, modifier = Modifier.fillMaxWidth())
                            TextButton(onClick = { MapaOffline.cancelar() }) { Text("Pausar") }
                        } else if (MapaOffline.erro.isNotEmpty() && MapaOffline.bytesParte(ctx, id) > 0) {
                            Text(MapaOffline.erro, fontSize = 12.sp, color = Color(0xFFE5736A))
                        }
                        Spacer(Modifier.height(4.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            if (remoto != null && !baixandoEste && (local == null || remoto.versao != local)) {
                                val parte = MapaOffline.bytesParte(ctx, id)
                                Button(onClick = {
                                    if (MapaOffline.noWifi(ctx)) MapaOffline.baixar(ctx, remoto) else confirmar4g = remoto
                                }, enabled = MapaOffline.baixando == null) {
                                    Text(when { parte > 0 -> "Continuar"; local == null -> "Baixar"; else -> "Atualizar" })
                                }
                            }
                            if (local != null && !baixandoEste) OutlinedButton(onClick = { apagar = id }) { Text("Apagar") }
                        }
                    }
                }
            }
            TextButton(onClick = { mapas = null; recarregar++ }) { Text("Atualizar a lista") }
            Text("Mapa: (c) colaboradores do OpenStreetMap (ODbL).", fontSize = 11.sp,
                 color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }

    confirmar4g?.let { m ->
        AlertDialog(onDismissRequest = { confirmar4g = null },
            title = { Text("Voce nao esta no Wi-Fi") },
            text = { Text("O mapa ${m.titulo} tem ${formatarBytes(m.bytes)}. Baixar pelos dados moveis assim mesmo?") },
            confirmButton = { TextButton(onClick = { confirmar4g = null; MapaOffline.baixar(ctx, m) }) { Text("Baixar") } },
            dismissButton = { TextButton(onClick = { confirmar4g = null }) { Text("Esperar o Wi-Fi") } })
    }
    apagar?.let { id ->
        AlertDialog(onDismissRequest = { apagar = null },
            title = { Text("Apagar o mapa do celular?") },
            text = { Text("Libera ${formatarBytes(MapaOffline.bytesNoCelular(ctx, id))}. Sem ele, o mapa de ruas so aparece com internet.") },
            confirmButton = { TextButton(onClick = { apagar = null; MapaOffline.apagar(ctx, id) }) {
                Text("Apagar", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton(onClick = { apagar = null }) { Text("Cancelar") } })
    }
}
