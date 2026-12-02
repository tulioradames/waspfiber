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

/** uma linha da tela: o mapa de um municipio (uma ou mais cidades da empresa) */
private class LinhaMapa(val id: String, val titulo: String, val remoto: MapaRemoto?, val minha: Boolean,
                        val estadoServidor: String)

/** Mapas de ruas guardados no celular (M0.10: um por cidade). Os das cidades do
 *  tecnico chegam sozinhos; as outras ele baixa aqui se quiser. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TelaMapasOffline(sessao: Sessao?, aoVoltar: () -> Unit, tratar: (ErroServidor) -> String) {
    val ctx = LocalContext.current
    var cidades by remember { mutableStateOf<List<Cidade>?>(null) }
    var aviso by remember { mutableStateOf("") }
    var recarregar by remember { mutableIntStateOf(0) }
    var confirmar4g by remember { mutableStateOf<MapaRemoto?>(null) }
    var apagar by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(recarregar) {
        aviso = ""
        try { cidades = Repo.cidades() } catch (e: ErroServidor) {
            aviso = if (e.semConexao) "Sem internet agora. Os mapas ja baixados continuam funcionando." else tratar(e)
            cidades = emptyList()
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                navigationIcon = { IconButton(onClick = aoVoltar) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Voltar") } },
                title = { Text("Mapas no celular", fontSize = 19.sp) },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(16.dp),
               verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("O mapa de ruas de cada cidade fica guardado no celular e funciona sem sinal. " +
                 "O das cidades que voce documenta chega sozinho; os outros voce baixa aqui. " +
                 "O satelite continua precisando de internet.",
                 fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (aviso.isNotEmpty()) Text(aviso, color = Color(0xFFF2B84B), fontSize = 13.sp)
            val lista = cidades
            if (lista == null) {
                Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
            } else {
                // um mapa por municipio; as cidades do tecnico primeiro
                val linhas = lista.filter { it.mapaId.isNotEmpty() }.groupBy { it.mapaId }.map { (mid, cs) ->
                    val c = cs.firstOrNull { it.mapaEstado == "pronto" } ?: cs.first()
                    LinhaMapa(mid, cs.joinToString(" / ") { it.titulo }, c.mapaRemoto(),
                              cs.any { it.ehMinha(sessao?.email) }, c.mapaEstado)
                }.toMutableList()
                // baixados que nao sao de nenhuma cidade da lista (ex.: o Nordeste da M0.9)
                for (id in MapaOffline.instalados.keys) if (linhas.none { it.id == id })
                    linhas += LinhaMapa(id, id.replaceFirstChar { it.uppercase() }, null, false, "")
                linhas.sortWith(compareBy({ !it.minha }, { MapaOffline.instalados[it.id] == null }, { it.titulo }))
                if (linhas.isEmpty()) Text("Nenhuma cidade com mapa ainda.")
                for (l in linhas) CartaoMapa(l, aoBaixar = { m ->
                    if (MapaOffline.noWifi(ctx) || m.bytes < 15_000_000) MapaOffline.baixar(ctx, m) else confirmar4g = m
                }, aoApagar = { apagar = l.id })
            }
            TextButton(onClick = { cidades = null; recarregar++ }) { Text("Atualizar a lista") }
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
            text = { Text("Libera ${formatarBytes(MapaOffline.bytesNoCelular(ctx, id))}. Sem ele, as ruas dessa cidade so aparecem com internet.") },
            confirmButton = { TextButton(onClick = { apagar = null; MapaOffline.apagar(ctx, id) }) {
                Text("Apagar", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton(onClick = { apagar = null }) { Text("Cancelar") } })
    }
}

@Composable
private fun CartaoMapa(l: LinhaMapa, aoBaixar: (MapaRemoto) -> Unit, aoApagar: () -> Unit) {
    val ctx = LocalContext.current
    val local = MapaOffline.instalados[l.id]
    val remoto = l.remoto
    val baixandoEste = MapaOffline.baixando == l.id
    Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant,
                                                                   contentColor = MaterialTheme.colorScheme.onSurface)) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(l.titulo, fontSize = 17.sp)
            if (l.minha) Text("Sua cidade - o mapa chega sozinho", fontSize = 12.sp, color = MaterialTheme.colorScheme.primary)
            val estado = when {
                baixandoEste -> "Baixando... %.0f%%".format(MapaOffline.progresso * 100)
                local != null && (remoto == null || remoto.versao == local) -> "No celular - funciona sem internet  •  ${formatarBytes(MapaOffline.bytesNoCelular(ctx, l.id))}"
                local != null -> "Tem versao nova  •  ${formatarBytes(remoto!!.bytes)}"
                remoto != null -> "Nao baixado  •  ${formatarBytes(remoto.bytes)}"
                l.estadoServidor == "gerando" -> "O servidor esta preparando este mapa (alguns minutos)"
                l.estadoServidor == "erro" -> "O servidor nao conseguiu preparar este mapa"
                else -> "Mapa ainda nao disponivel no servidor"
            }
            Text(estado, fontSize = 13.sp, color = if (local != null && (remoto == null || remoto.versao == local))
                Color(0xFF5AD18A) else MaterialTheme.colorScheme.onSurfaceVariant)
            if (baixandoEste) {
                LinearProgressIndicator(progress = { MapaOffline.progresso }, modifier = Modifier.fillMaxWidth())
                TextButton(onClick = { MapaOffline.cancelar() }) { Text("Pausar") }
            } else if (MapaOffline.erro.isNotEmpty() && MapaOffline.bytesParte(ctx, l.id) > 0) {
                Text(MapaOffline.erro, fontSize = 12.sp, color = Color(0xFFE5736A))
            }
            Spacer(Modifier.height(4.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                if (remoto != null && !baixandoEste && (local == null || remoto.versao != local)) {
                    Button(onClick = { aoBaixar(remoto) }, enabled = MapaOffline.baixando == null) {
                        Text(when { MapaOffline.bytesParte(ctx, l.id) > 0 -> "Continuar"; local == null -> "Baixar"; else -> "Atualizar" })
                    }
                }
                if (local != null && !baixandoEste) OutlinedButton(onClick = aoApagar) { Text("Apagar") }
            }
        }
    }
}
