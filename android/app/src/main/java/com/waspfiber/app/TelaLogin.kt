package com.waspfiber.app

import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.wrapContentWidth
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExposedDropdownMenuBox
import androidx.compose.material3.ExposedDropdownMenuDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.MenuAnchorType
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch

/** Entrar no WaspFiber / Criar conta - igual ao programa de PC: escolhe a
 *  empresa e o e-mail ja vem com o @dominio dela. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TelaLogin(avisoInicial: String, aoEntrar: (Sessao) -> Unit) {
    val ctx = LocalContext.current
    val escopo = rememberCoroutineScope()
    var empresas by remember { mutableStateOf<List<Empresa>?>(null) }
    var empresa by remember { mutableStateOf<Empresa?>(null) }
    var dominio by remember { mutableStateOf("") }
    var abertoEmpresa by remember { mutableStateOf(false) }
    var criar by remember { mutableStateOf(false) }
    var nome by remember { mutableStateOf("") }
    val lembrado = remember { Preferencias.ultimoEmail(ctx) }
    var local by remember { mutableStateOf(lembrado.substringBefore("@")) }
    var senha by remember { mutableStateOf("") }
    var senha2 by remember { mutableStateOf("") }
    var mensagem by remember { mutableStateOf(avisoInicial) }
    var mensagemOk by remember { mutableStateOf(false) }
    var ocupado by remember { mutableStateOf(false) }
    var tentativa by remember { mutableStateOf(0) }

    LaunchedEffect(tentativa) {
        try {
            val lista = Api.empresas()
            empresas = lista
            val dom = lembrado.substringAfter("@", "")
            empresa = lista.firstOrNull { dom in it.dominios } ?: lista.singleOrNull()
            dominio = empresa?.dominios?.firstOrNull() ?: ""
            if (mensagem.startsWith("Sem conexão")) mensagem = ""
        } catch (e: ErroServidor) {
            mensagem = "Sem conexão com o WaspFiber. Confira a internet e toque em Tentar de novo."
        }
    }

    fun emailCompleto(): String? {
        val l = local.trim().lowercase()
        if (empresa == null || l.isEmpty() || "@" in l || " " in l) return null
        return "$l@$dominio"
    }

    fun enviar() {
        mensagemOk = false
        val email = emailCompleto()
        when {
            empresas == null -> { tentativa++; mensagem = "Buscando as empresas..."; return }
            empresa == null -> { mensagem = "Escolha a sua empresa."; return }
            email == null -> { mensagem = "Digite o seu e-mail (só a parte antes do @)."; return }
            senha.isEmpty() -> { mensagem = "Digite a senha."; return }
            criar && nome.isBlank() -> { mensagem = "Informe o seu nome."; return }
            criar && senha != senha2 -> { mensagem = "As duas senhas não conferem."; return }
            criar && senha.length < 8 -> { mensagem = "A senha precisa ter pelo menos 8 caracteres."; return }
        }
        ocupado = true
        mensagem = ""
        escopo.launch {
            try {
                if (criar) {
                    val r = Api.criarConta(nome.trim(), email!!, senha)
                    criar = false
                    senha = ""; senha2 = ""
                    mensagemOk = true
                    mensagem = textoContaCriada(r)
                } else {
                    val s = Api.entrar(email!!, senha)
                    senha = ""
                    aoEntrar(s)
                }
            } catch (e: ErroServidor) {
                mensagem = e.message ?: "Erro"
                // M0.18: a senha fica (oculta) pra corrigir um erro de digitacao;
                // qualquer mudanca nela ja tira a mensagem de erro
            } finally {
                ocupado = false
            }
        }
    }

    // W1.0: o mesmo formulario da tela de acesso da web (.acesso-form): marca, titulo,
    // frase curta, campos com o rotulo em cima, botao verde inteiro e o credito no pe
    val limpar = { if (!mensagemOk && !mensagem.startsWith("Sem conexão")) mensagem = "" }
    Surface(color = MaterialTheme.colorScheme.surface, modifier = Modifier.fillMaxSize()) {
        Column(
            Modifier.fillMaxSize().systemBarsPadding().imePadding().wrapContentWidth()
                .widthIn(max = 468.dp).fillMaxWidth().verticalScroll(rememberScrollState())
                .padding(horizontal = 26.dp, vertical = 24.dp),
            horizontalAlignment = Alignment.Start,
        ) {
            Spacer(Modifier.height(if (criar) 4.dp else 28.dp))
            MarcaWaspFiber(grande = true)
            Spacer(Modifier.height(28.dp))
            Text(if (criar) "Criar conta" else "Entrar", style = MaterialTheme.typography.headlineSmall.copy(
                fontSize = 24.sp, fontWeight = androidx.compose.ui.text.font.FontWeight.SemiBold))
            Text(if (criar) "Depois de criar, confirme pelo link que chega no seu e-mail."
                 else "Use o e-mail e a senha da sua conta WaspFiber.",
                 modifier = Modifier.padding(top = 6.dp), style = MaterialTheme.typography.bodyMedium,
                 color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.height(24.dp))

            Text("Empresa", style = MaterialTheme.typography.labelMedium.copy(fontSize = 13.sp,
                 fontWeight = androidx.compose.ui.text.font.FontWeight.SemiBold), modifier = Modifier.padding(bottom = 6.dp))
            ExposedDropdownMenuBox(expanded = abertoEmpresa,
                                   onExpandedChange = { abertoEmpresa = it && empresas != null }) {
                OutlinedTextField(
                    value = empresa?.nome ?: if (empresas == null) "Carregando as empresas..." else "Escolha a sua empresa",
                    onValueChange = {}, readOnly = true, singleLine = true,
                    trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = abertoEmpresa) },
                    shape = MaterialTheme.shapes.extraSmall,
                    colors = OutlinedTextFieldDefaults.colors(
                        unfocusedContainerColor = MaterialTheme.colorScheme.surfaceContainerLow,
                        focusedContainerColor = MaterialTheme.colorScheme.surface,
                        unfocusedBorderColor = MaterialTheme.colorScheme.outlineVariant),
                    modifier = Modifier.fillMaxWidth().menuAnchor(MenuAnchorType.PrimaryNotEditable, true),
                )
                ExposedDropdownMenu(expanded = abertoEmpresa, onDismissRequest = { abertoEmpresa = false }) {
                    empresas.orEmpty().forEach { e ->
                        DropdownMenuItem(text = { Text(e.nome) }, onClick = {
                            empresa = e
                            dominio = e.dominios.firstOrNull() ?: ""
                            abertoEmpresa = false
                        })
                    }
                }
            }
            if (criar) {
                CampoWeb(nome, { nome = it }, "Seu nome", Modifier.padding(top = 14.dp))
            }
            CampoWeb(
                local, { novo ->
                    limpar()
                    // colou o e-mail inteiro? escolhe a empresa pelo dominio
                    if ("@" in novo && empresas != null) {
                        val dom = novo.substringAfter("@").trim().lowercase()
                        empresas!!.firstOrNull { dom in it.dominios }?.let {
                            empresa = it; dominio = dom
                        }
                        local = novo.substringBefore("@")
                    } else local = novo
                },
                if (criar) "E-mail da empresa" else "E-mail", Modifier.padding(top = 14.dp),
                dica = "voce",
                sufixo = {
                    Text(if (dominio.isNotEmpty()) "@$dominio" else "@ ...",
                         color = MaterialTheme.colorScheme.primary,
                         modifier = Modifier.padding(start = 2.dp))
                },
                teclado = KeyboardOptions(keyboardType = KeyboardType.Email),
            )
            if ((empresa?.dominios?.size ?: 0) > 1) {
                // mais de um dominio: troca tocando
                TextButton(onClick = {
                    val d = empresa!!.dominios
                    dominio = d[(d.indexOf(dominio) + 1) % d.size]
                }) { Text("Trocar o final do e-mail (@$dominio)") }
            }
            CampoWeb(senha, { senha = it; limpar() }, "Senha", Modifier.padding(top = 14.dp),
                     ajuda = if (criar) "Pelo menos 8 caracteres." else "",
                     visual = PasswordVisualTransformation(),
                     // M0.17: o "Entrar" do teclado entra (na criacao, vai pra repetir a senha)
                     teclado = KeyboardOptions(keyboardType = KeyboardType.Password,
                         imeAction = if (criar) androidx.compose.ui.text.input.ImeAction.Next
                                     else androidx.compose.ui.text.input.ImeAction.Go),
                     acoes = androidx.compose.foundation.text.KeyboardActions(onGo = { if (!ocupado) enviar() }))
            if (criar) {
                CampoWeb(senha2, { senha2 = it; limpar() }, "Repita a senha", Modifier.padding(top = 14.dp),
                         visual = PasswordVisualTransformation(),
                         teclado = KeyboardOptions(keyboardType = KeyboardType.Password,
                             imeAction = androidx.compose.ui.text.input.ImeAction.Go),
                         acoes = androidx.compose.foundation.text.KeyboardActions(onGo = { if (!ocupado) enviar() }))
            }
            if (mensagem.isNotEmpty()) {
                Text(mensagem, fontSize = 13.sp,
                     color = if (mensagemOk) MaterialTheme.colorScheme.secondary else MaterialTheme.colorScheme.error,
                     modifier = Modifier.fillMaxWidth().padding(top = 12.dp))
            }
            Spacer(Modifier.height(18.dp))
            BotaoPrimario(if (criar) "Criar conta" else "Entrar", { enviar() }, Modifier.fillMaxWidth().height(46.dp),
                          habilitado = !ocupado, conteudo = if (ocupado) ({
                CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp,
                                          color = MaterialTheme.colorScheme.onPrimary)
            }) else null)
            if (empresas == null && mensagem.startsWith("Sem conexão")) {
                TextButton(onClick = { tentativa++ }) { Text("Tentar de novo") }
            }
            Row(verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center, modifier = Modifier.fillMaxWidth().padding(top = 12.dp)) {
                Text(if (criar) "Já tem conta?" else "Ainda não tem conta?",
                     color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 14.sp)
                TextButton(onClick = { criar = !criar; mensagem = ""; mensagemOk = false }) {
                    Text(if (criar) "Entrar" else "Criar conta")
                }
            }
            Spacer(Modifier.height(32.dp))
            Creditos()
            Box(Modifier.height(12.dp)) {}
        }
    }
}

/** M1.6 (servidor B1.9): a conta nova e liberada pelo link do e-mail. A "mensagem" do
 *  servidor aparece como veio; sem ela (servidor antigo), um texto conforme o status. */
fun textoContaCriada(r: org.json.JSONObject): String {
    r.optString("mensagem").trim().takeIf { it.isNotEmpty() }?.let { return it }
    return when (r.optString("status")) {
        "ativo" -> "Conta criada. Já pode entrar com o seu e-mail e a senha."       // M1.4: ja liberada
        "pendente", "aguardando" -> "Pedido enviado para a ${r.optString("empresa_nome").ifEmpty { "empresa" }}. " +
            "Assim que o administrador aprovar, entre com o seu e-mail e a senha."
        else -> "Conta criada. Abra o link de confirmação que enviamos para o seu e-mail e depois entre com o e-mail e a senha."
    }
}
