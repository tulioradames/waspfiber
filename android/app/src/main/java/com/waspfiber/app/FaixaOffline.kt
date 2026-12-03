package com.waspfiber.app

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CloudOff
import androidx.compose.material.icons.filled.CloudUpload
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

private val AMARELO = Color(0xFFF2B84B)

/** Faixa no alto das telas: sem internet, alteracoes aguardando envio e
 *  conflitos (alguem salvou o mesmo local antes). */
@Composable
fun FaixaOffline() {
    // M0.17: o aparelho sem rede ja liga a faixa (antes so depois de uma ida ao servidor)
    val sem = EstadoOffline.semConexao || !MapaOffline.comRede
    val pend = EstadoOffline.pendentes
    val conflitos = pend.filter { it.conflito.isNotEmpty() || it.erro.isNotEmpty() }
    val aguardando = pend.size - conflitos.size
    if (!sem && pend.isEmpty()) return
    Column(Modifier.fillMaxWidth().background(Color(0xFF2A2416)).padding(horizontal = 14.dp, vertical = 6.dp),
           verticalArrangement = Arrangement.spacedBy(2.dp)) {
        if (sem) Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Default.CloudOff, null, tint = AMARELO, modifier = Modifier.size(16.dp))
            Spacer(Modifier.width(8.dp))
            Text("Sem internet" + Repo.textoBaixado().let { if (it.isEmpty()) "" else " — mostrando o que foi baixado ($it)" },
                 color = AMARELO, fontSize = 12.sp)
        }
        if (aguardando > 0) Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Default.CloudUpload, null, tint = AMARELO, modifier = Modifier.size(16.dp))
            Spacer(Modifier.width(8.dp))
            Text("${quantos(aguardando, "alteração salva", "alterações salvas")} no celular, aguardando envio",
                 color = Color(0xFFEEF1F4), fontSize = 12.sp, modifier = Modifier.weight(1f))
            if (EstadoOffline.enviando) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
            else TextButton(onClick = { Repo.enviarDepois() }) { Text("Enviar agora", fontSize = 12.sp) }
        }
        for (p in conflitos) Column {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Default.Warning, null, tint = Color(0xFFE5736A), modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(8.dp))
                Text(if (p.conflito.isNotEmpty()) "${p.titulo}: ${p.conflito} salvou antes de você enviar."
                     else "${p.titulo}: o servidor recusou (${p.erro}).",
                     color = Color(0xFFEEF1F4), fontSize = 12.sp)
            }
            Row {
                TextButton(onClick = { Repo.manterMinha(p) }) { Text("Manter a minha", fontSize = 12.sp) }
                TextButton(onClick = { Repo.usarDoServidor(p) }) { Text("Usar a do servidor", fontSize = 12.sp) }
            }
        }
    }
}
