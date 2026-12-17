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
import androidx.compose.material.icons.outlined.CloudOff
import androidx.compose.material.icons.outlined.CloudUpload
import androidx.compose.material.icons.outlined.Warning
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
// M0.19: no Modo Sol a faixa e ambar claro (antes ficava marrom-escura no topo claro)
private val SOL_FUNDO = Color(0xFFFEF3C7)
private val SOL_TEXTO = Color(0xFF78350F)

/** Faixa no alto das telas: sem internet, alteracoes aguardando envio e
 *  conflitos (alguem salvou o mesmo local antes). */
@Composable
fun FaixaOffline() {
    // M0.17: o aparelho sem rede ja liga a faixa (antes so depois de uma ida ao servidor)
    val sem = EstadoOffline.semConexao || !MapaOffline.comRede
    val pend = EstadoOffline.pendentes
    val conflitos = pend.filter { it.conflito.isNotEmpty() || it.erro.isNotEmpty() }
    val aguardando = pend.size - conflitos.size
    val recusadas = EstadoOffline.fotosRecusadas
    if (!sem && pend.isEmpty() && recusadas.isEmpty()) return
    val sol = Tema.sol
    val destaque = if (sol) SOL_TEXTO else AMARELO
    val texto = if (sol) SOL_TEXTO else Color(0xFFEEF1F4)
    Column(Modifier.fillMaxWidth().background(if (sol) SOL_FUNDO else Color(0xFF2A2416)).padding(horizontal = 14.dp, vertical = 6.dp),
           verticalArrangement = Arrangement.spacedBy(2.dp)) {
        if (sem) Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Outlined.CloudOff, null, tint = destaque, modifier = Modifier.size(16.dp))
            Spacer(Modifier.width(8.dp))
            Text("Sem internet" + Repo.textoBaixado().let { if (it.isEmpty()) "" else " — mostrando o que foi baixado ($it)" },
                 color = destaque, fontSize = 12.sp)
        }
        if (aguardando > 0) Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Outlined.CloudUpload, null, tint = destaque, modifier = Modifier.size(16.dp))
            Spacer(Modifier.width(8.dp))
            Text("${quantos(aguardando, "alteração salva", "alterações salvas")} no celular, aguardando envio",
                 color = texto, fontSize = 12.sp, modifier = Modifier.weight(1f))
            if (EstadoOffline.enviando) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
            else TextButton(onClick = { Repo.enviarDepois() }) { Text("Enviar agora", fontSize = 12.sp, color = if (sol) SOL_TEXTO else Color.Unspecified) }
        }
        val corBotao = if (sol) SOL_TEXTO else Color.Unspecified
        for (p in conflitos) Column {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Outlined.Warning, null, tint = if (sol) Color(0xFFB42318) else Color(0xFFE5736A), modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(8.dp))
                Text(when {
                         // M1.6: exclusao recusada porque o local mudou no servidor depois
                         p.excluir && p.conflito.isNotEmpty() -> "${p.titulo}: ${p.conflito} alterou este local depois. Excluir mesmo assim?"
                         // M1.6: excluido no servidor (ex.: no PC) antes desta alteracao subir
                         p.apagado -> "${p.titulo}: este local foi excluído no servidor. Criar de novo com as suas alterações?"
                         p.conflito.isNotEmpty() -> "${p.titulo}: ${p.conflito} salvou antes de você enviar."
                         else -> "${p.titulo}: o servidor recusou (${p.erro})."
                     },
                     color = texto, fontSize = 12.sp)
            }
            Row {
                when {
                    p.apagado -> {
                        TextButton(onClick = { Repo.recriar(p) }) { Text("Recriar", fontSize = 12.sp, color = corBotao) }
                        TextButton(onClick = { Repo.usarDoServidor(p) }) { Text("Descartar", fontSize = 12.sp, color = corBotao) }
                    }
                    p.excluir -> {
                        TextButton(onClick = { Repo.manterMinha(p) }) {
                            Text(if (p.conflito.isNotEmpty()) "Excluir mesmo assim" else "Tentar de novo", fontSize = 12.sp, color = corBotao) }
                        TextButton(onClick = { Repo.usarDoServidor(p) }) { Text("Não excluir", fontSize = 12.sp, color = corBotao) }
                    }
                    else -> {
                        TextButton(onClick = { Repo.manterMinha(p) }) { Text("Manter a minha", fontSize = 12.sp, color = corBotao) }
                        TextButton(onClick = { Repo.usarDoServidor(p) }) { Text("Usar a do servidor", fontSize = 12.sp, color = corBotao) }
                    }
                }
            }
        }
        // M1.6: foto recusada pelo servidor (ex.: grande demais) fica no celular ate a pessoa decidir
        if (recusadas.isNotEmpty()) Column {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Outlined.Warning, null, tint = if (sol) Color(0xFFB42318) else Color(0xFFE5736A), modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(8.dp))
                Text(recusadas, color = texto, fontSize = 12.sp)
            }
            Row {
                TextButton(onClick = { Repo.fotosRecusadas(tentarDeNovo = true) }) { Text("Tentar de novo", fontSize = 12.sp, color = corBotao) }
                TextButton(onClick = { Repo.fotosRecusadas(tentarDeNovo = false) }) { Text("Descartar", fontSize = 12.sp, color = corBotao) }
            }
        }
    }
}
