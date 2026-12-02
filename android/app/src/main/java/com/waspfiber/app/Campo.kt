package com.waspfiber.app

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.concurrent.TimeUnit

/**
 * Roteiro do tecnico (M0.10): o administrador cadastra a cidade no PC e marca
 * os tecnicos. O celular de cada um confere o servidor de tempos em tempos
 * (sem Google: o proprio app pergunta, a cada ~15 min, so com internet) e,
 * quando aparece uma cidade nova pra ele:
 *   1. guarda a cidade inteira no celular (funciona sem internet),
 *   2. baixa o mapa de ruas so daquela cidade (quando o servidor terminar de recortar),
 *   3. mostra uma notificacao. Tocar nela abre a cidade.
 */
object Campo {
    const val CANAL = "cidades"
    const val EXTRA_CIDADE = "abrir_cidade"
    private const val TRABALHO = "verificar-cidades"
    private val trava = Mutex()

    /** liga a conferencia periodica (chamar com a pessoa logada) e confere ja */
    fun agendar(ctx: Context) {
        val wm = WorkManager.getInstance(ctx)
        val comRede = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
        wm.enqueueUniquePeriodicWork(TRABALHO, ExistingPeriodicWorkPolicy.KEEP,
            PeriodicWorkRequestBuilder<VerificarCidades>(15, TimeUnit.MINUTES).setConstraints(comRede).build())
        wm.enqueueUniqueWork("$TRABALHO-agora", ExistingWorkPolicy.REPLACE,
            OneTimeWorkRequestBuilder<VerificarCidades>().setConstraints(comRede).build())
    }

    fun parar(ctx: Context) {
        WorkManager.getInstance(ctx).cancelUniqueWork(TRABALHO)
    }

    private fun prefs(ctx: Context) = ctx.getSharedPreferences("waspfiber_campo", Context.MODE_PRIVATE)

    /** a conferencia: devolve quantas cidades novas chegaram */
    suspend fun verificar(ctx: Context): Int = trava.withLock {
        val s = Preferencias.sessao(ctx) ?: return@withLock 0
        Api.token = s.token
        if (!Repo.iniciado) Repo.iniciar(ctx, s.empresa)
        MapaOffline.carregar(ctx)
        val cidades = try { Repo.cidades() } catch (e: ErroServidor) { return@withLock 0 }
        val chave = "avisadas_" + s.email.lowercase()
        val avisadas = prefs(ctx).getStringSet(chave, emptySet())!!.toMutableSet()
        var novas = 0
        for (c in cidades.filter { it.ehMinha(s.email) }) {
            try { Repo.guardarCidade(c.id) } catch (_: ErroServidor) { }
            c.mapaRemoto()?.let { m ->
                try { MapaOffline.baixarAgora(ctx, m) } catch (_: ErroServidor) { } catch (_: java.io.IOException) { }
            }
            if (c.id !in avisadas) {
                notificar(ctx, c)
                avisadas += c.id
                prefs(ctx).edit().putStringSet(chave, avisadas).apply()
                novas++
            }
        }
        novas
    }

    fun criarCanal(ctx: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val canal = NotificationChannel(CANAL, "Cidades novas pra documentar",
                                            NotificationManager.IMPORTANCE_HIGH)
            canal.description = "Aviso quando o administrador coloca voce numa cidade"
            ctx.getSystemService(NotificationManager::class.java).createNotificationChannel(canal)
        }
    }

    private fun notificar(ctx: Context, c: Cidade) {
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(
                ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        criarCanal(ctx)
        val abrir = Intent(ctx, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP
            putExtra(EXTRA_CIDADE, c.id)
        }
        val pi = PendingIntent.getActivity(ctx, c.id.hashCode(), abrir,
                                           PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val mapa = if (c.mapaId.isNotEmpty() && MapaOffline.instalados.containsKey(c.mapaId))
            "O mapa de ruas ja esta no celular (funciona sem internet)."
        else if (c.mapaEstado == "gerando") "O mapa de ruas chega em alguns minutos."
        else "A cidade ja esta no celular."
        val n = NotificationCompat.Builder(ctx, CANAL)
            .setSmallIcon(R.drawable.ic_notificacao)
            .setContentTitle("Nova cidade pra documentar: ${c.titulo}")
            .setContentText(mapa)
            .setStyle(NotificationCompat.BigTextStyle().bigText(
                "Voce foi escalado para documentar ${c.titulo}. $mapa Toque para abrir."))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setContentIntent(pi)
            .setAutoCancel(true)
            .build()
        try { NotificationManagerCompat.from(ctx).notify(c.id.hashCode(), n) } catch (_: SecurityException) { }
    }
}

class VerificarCidades(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        Campo.verificar(applicationContext)
        return Result.success()
    }
}
