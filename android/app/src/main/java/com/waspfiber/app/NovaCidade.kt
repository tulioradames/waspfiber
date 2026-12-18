package com.waspfiber.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch

/**
 * Nova cidade (M0.11): 1o o ESTADO, depois a cidade escolhida na lista de
 * municipios dele (com busca). Escolher ja cria e abre a cidade no mapa dela.
 * aoCriar devolve a mensagem de erro (ou "" se deu certo).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun DialogoNovaCidade(aoCancelar: () -> Unit, aoCriar: suspend (nome: String, uf: String) -> String) {
    val ctx = LocalContext.current
    val ufs = remember { Municipios.ufs(ctx) }
    var uf by remember { mutableStateOf("") }
    var busca by remember { mutableStateOf("") }
    var erro by remember { mutableStateOf("") }
    var criando by remember { mutableStateOf(false) }
    val escopo = androidx.compose.runtime.rememberCoroutineScope()
    val lista = remember(uf) { Municipios.daUf(ctx, uf) }
    val chave = Municipios.chave(busca)
    val filtrada = remember(lista, chave) { lista.filter { Municipios.chave(it.nome).contains(chave) } }

    AlertDialog(
        onDismissRequest = aoCancelar,
        title = { Text(if (uf.isEmpty()) "Nova cidade: estado" else "Nova cidade em $uf") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (uf.isEmpty()) {
                    Text("Escolha o estado:", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        for (u in ufs) FilterChip(selected = false, onClick = { uf = u; busca = "" },
                                                  label = { Text(u, fontSize = 16.sp) })
                    }
                } else {
                    OutlinedTextField(busca, { busca = it }, label = { Text("Procurar cidade") },
                                      singleLine = true, modifier = Modifier.fillMaxWidth())
                    Text("${filtrada.size} de ${lista.size} cidades", fontSize = 12.sp,
                         color = MaterialTheme.colorScheme.onSurfaceVariant)
                    LazyColumn(Modifier.fillMaxWidth().height(320.dp)) {
                        items(filtrada, key = { it.nome }) { m ->
                            Text(m.nome, fontSize = 16.sp, modifier = Modifier.fillMaxWidth()
                                .tocavel {
                                    if (criando) return@tocavel
                                    criando = true; erro = ""
                                    escopo.launch {
                                        erro = aoCriar(m.nome, uf)
                                        criando = false
                                    }
                                }.padding(vertical = 12.dp, horizontal = 4.dp))
                            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                        }
                    }
                }
                if (criando) Text("Criando...", color = MaterialTheme.colorScheme.primary)
                if (erro.isNotEmpty()) Text(erro, color = MaterialTheme.colorScheme.error)
            }
        },
        confirmButton = {},
        dismissButton = {
            if (uf.isNotEmpty()) TextButton(onClick = { uf = ""; erro = "" }) { Text("Trocar o estado") }
            TextButton(onClick = aoCancelar) { Text("Cancelar") }
        },
    )
}
