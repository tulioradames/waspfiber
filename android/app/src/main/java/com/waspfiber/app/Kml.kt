package com.waspfiber.app

import org.json.JSONArray
import org.json.JSONObject
import org.w3c.dom.Element
import org.w3c.dom.Node
import java.io.ByteArrayInputStream
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.io.FilterInputStream
import java.io.InputStream
import java.text.Normalizer
import java.util.Locale
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream
import javax.xml.parsers.DocumentBuilderFactory

/** M0.38: KML / KMZ (Google Earth, My Maps, geoGRID) <-> WaspFiber. O mesmo
 *  formato do PC (waspfiber_kml.py): pontos viram itens do mapa, linhas viram
 *  traçados da cidade; o tipo vai em ExtendedData "wasp_tipo". */
object Kml {
    const val MAX_KML = 100 * 1024 * 1024
    const val COR_TRACADO = "#e2702a"
    val CORES = mapOf("POP" to "#406695", "CEO" to "#925a23", "CTO" to "#236e62",
                      "RESERVA" to "#6a4c9c", "FALHA" to "#b3362f", "POSTE" to "#5b6470")
    /** M1.5: sem wasp_poste, um CEO/CTO/Reserva a ate esta distancia de um poste fica preso nele */
    const val RAIO_POSTE_M = 3.0

    /** poste: o nome do poste onde o ponto fica (ExtendedData wasp_poste) */
    data class Ponto(val nome: String, val lat: Double, val lon: Double, val desc: String,
                     val pasta: String, val tipo: String, val endereco: String = "", val poste: String = "")
    data class Linha(val nome: String, val pontos: List<Pair<Double, Double>>, val cor: String,
                     val desc: String, val pasta: String)
    data class Lido(val titulo: String, val pontos: List<Ponto>, val linhas: List<Linha>, val poligonos: Int)
    data class Grupo(val pasta: String, val pontos: List<Ponto>, val sugerido: String, val misturado: Boolean)

    class ErroKml(msg: String) : Exception(msg)

    // ------------------------------------------------------------ adivinhar
    private fun semAcento(s: String) = Normalizer.normalize(s, Normalizer.Form.NFD)
        .replace(Regex("\\p{M}+"), "").lowercase(Locale.ROOT)

    private val regras = listOf(
        "FALHA" to Regex("\\bfalha|\\brompimento|\\brompid|\\bavaria"),
        "RESERVA" to Regex("\\breserva|\\bsobra\\b"),
        "POP" to Regex("\\bpops?\\b|\\bpop[-_ ]|\\bcpd\\b|\\bolt\\b"),
        "CEO" to Regex("\\bceos?\\b|\\bceo[-_ 0-9]|\\bemenda|\\bcx\\.? ?emenda"),
        "CTO" to Regex("\\bctos?\\b|\\bcto[-_ 0-9]|\\bnaps?\\b|\\bcaixa de atendimento|\\bterminal"),
        // M1.5: depois das caixas - "CTO Poste 33" e CTO
        "POSTE" to Regex("\\bpostes?\\b|\\bposte[-_ 0-9]|\\bpst[-_ ]?[0-9]"),
    )

    fun adivinharTipo(vararg textos: String): String {
        for (t0 in textos) {
            val t = semAcento(t0)
            for ((tipo, r) in regras) if (r.containsMatchIn(t)) return tipo
        }
        return ""
    }

    // ------------------------------------------------------------ ler
    /** M1.6: fluxo que para com ErroKml passado o limite e que o parser XML nao fecha
     *  (o ZipInputStream continua aberto pra procurar o doc.kml) */
    private class Limitado(ent: InputStream, private val limite: Long, private val msg: String) : FilterInputStream(ent) {
        private var lidos = 0L
        private fun contar(n: Long) { if (n > 0) { lidos += n; if (lidos > limite) throw ErroKml(msg) } }
        override fun read(): Int = super.read().also { if (it >= 0) contar(1) }
        override fun read(b: ByteArray, off: Int, len: Int): Int = super.read(b, off, len).also { contar(it.toLong()) }
        override fun close() {}
    }

    /** M1.6: le o KML de um fluxo (arquivo .kml ou .kmz) sem carregar o arquivo inteiro em
     *  bytes: o KMZ e aberto direto como zip e o .kml de dentro vai direto pro parser. */
    fun lerFluxo(ent0: InputStream): Lido {
        val ent = BufferedInputStream(ent0, 65536)
        ent.mark(4)
        val zip = ent.read() == 'P'.code && ent.read() == 'K'.code
        ent.reset()
        if (!zip) return lerKml(Limitado(ent, MAX_KML.toLong(), "Arquivo KML grande demais."))
        val z = ZipInputStream(ent)
        var achado: Lido? = null
        var e: ZipEntry? = z.nextEntry
        while (e != null) {
            val nome = e.name.lowercase(Locale.ROOT)
            // o doc.kml vale mais; sem ele, o primeiro .kml (o mesmo de antes)
            if (nome.endsWith(".kml") && (achado == null || nome == "doc.kml")) {
                achado = lerKml(Limitado(z, MAX_KML.toLong(), "O KML de dentro do KMZ é grande demais."))
                if (nome == "doc.kml") break
            }
            e = z.nextEntry
        }
        return achado ?: throw ErroKml("Este KMZ não tem nenhum .kml dentro.")
    }

    private fun tag(n: Node) = (n.localName ?: n.nodeName).substringAfter(':')
    private fun filhos(n: Node): List<Element> {
        val l = n.childNodes
        return (0 until l.length).mapNotNull { l.item(it) as? Element }
    }
    private fun filho(n: Node, nome: String) = filhos(n).firstOrNull { tag(it) == nome }
    private fun texto(n: Node?, nome: String) = n?.let { filho(it, nome)?.textContent?.trim() }.orEmpty()

    private fun corKml(abgr: String): String {
        val c = abgr.trim().removePrefix("#")
        if (!Regex("[0-9a-fA-F]{8}").matches(c)) return ""
        return ("#" + c.substring(6, 8) + c.substring(4, 6) + c.substring(2, 4)).lowercase(Locale.ROOT)
    }

    private fun paraKml(cor: String): String {
        val c = cor.removePrefix("#")
        if (!Regex("[0-9a-fA-F]{6}").matches(c)) return "ff2a70e2"
        return ("ff" + c.substring(4, 6) + c.substring(2, 4) + c.substring(0, 2)).lowercase(Locale.ROOT)
    }

    private fun coordenadas(t: String): List<Pair<Double, Double>> = t.trim().split(Regex("\\s+")).mapNotNull {
        val p = it.split(",")
        val lon = p.getOrNull(0)?.toDoubleOrNull(); val lat = p.getOrNull(1)?.toDoubleOrNull()
        if (lat != null && lon != null && lat in -90.0..90.0 && lon in -180.0..180.0) lat to lon else null
    }

    fun limparDescricao(t0: String): String {
        var t = t0.replace(Regex("(?i)<br\\s*/?>|</p>|</div>|</tr>|</li>"), "\n")
        t = t.replace(Regex("(?s)<[^>]+>"), " ")
        t = desescaparHtml(t)
        val espacos = Regex("[ \\t\\u00a0]+")
        val saida = ArrayList<String>()
        for (bruta in t.lines()) {
            val l: String = bruta.replace(espacos, " ").trim()
            if (l.isNotEmpty() || (saida.isNotEmpty() && saida[saida.size - 1].isNotEmpty())) saida.add(l)
        }
        return saida.joinToString("\n").trim()
    }

    private val entidades = mapOf("amp" to "&", "lt" to "<", "gt" to ">", "quot" to "\"", "apos" to "'", "nbsp" to " ")
    fun desescaparHtml(t: String): String = Regex("&(#x[0-9a-fA-F]+|#[0-9]+|[a-zA-Z]+);").replace(t) { m ->
        val e = m.groupValues[1]
        when {
            e.startsWith("#x") -> e.substring(2).toIntOrNull(16)?.let { String(Character.toChars(it)) } ?: m.value
            e.startsWith("#") -> e.substring(1).toIntOrNull()?.let { String(Character.toChars(it)) } ?: m.value
            else -> entidades[e.lowercase(Locale.ROOT)] ?: m.value
        }
    }

    fun ler(bytes: ByteArray): Lido = lerFluxo(ByteArrayInputStream(bytes))

    /** o KML (texto) de um fluxo: confere o comeco (sem DOCTYPE/entidades) e monta o Lido */
    private fun lerKml(ent0: InputStream): Lido {
        val ent = BufferedInputStream(ent0, 65536)
        ent.mark(4096)
        val inicio = ByteArray(4096)
        var n = 0
        while (n < inicio.size) { val k = ent.read(inicio, n, inicio.size - n); if (k < 0) break; n += k }
        ent.reset()
        val cabeca = String(inicio, 0, n, Charsets.ISO_8859_1).uppercase(Locale.ROOT)
        if ("<!ENTITY" in cabeca || "<!DOCTYPE" in cabeca) throw ErroKml("KML com DOCTYPE/entidades não é aceito.")
        val doc = try {
            val f = DocumentBuilderFactory.newInstance()
            f.isNamespaceAware = true
            runCatching { f.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true) }
            f.isExpandEntityReferences = false
            f.newDocumentBuilder().parse(ent)
        } catch (e: ErroKml) { throw e
        } catch (e: Exception) { throw ErroKml("Não consegui ler o KML: ${e.message}") }
        val raiz = doc.documentElement ?: throw ErroKml("Arquivo vazio.")
        if (tag(raiz) !in setOf("kml", "Document", "Folder")) throw ErroKml("Isto não parece um arquivo KML.")

        val estilos = HashMap<String, String>(); val mapas = HashMap<String, String>()
        fun varrer(n: Element) {
            for (f in filhos(n)) {
                val id = f.getAttribute("id")
                when (tag(f)) {
                    "Style" -> if (id.isNotEmpty()) estilos[id] = filho(f, "LineStyle")?.let { corKml(texto(it, "color")) }.orEmpty()
                    "StyleMap" -> if (id.isNotEmpty()) filhos(f).filter { tag(it) == "Pair" && texto(it, "key") == "normal" }
                        .firstOrNull()?.let { mapas[id] = texto(it, "styleUrl").removePrefix("#") }
                }
                varrer(f)
            }
        }
        varrer(raiz)
        fun corDe(pm: Element): String {
            filho(pm, "Style")?.let { st -> filho(st, "LineStyle")?.let { corKml(texto(it, "color")) }?.let { if (it.isNotEmpty()) return it } }
            val url = texto(pm, "styleUrl")
            if (url.startsWith("#")) { val sid = url.substring(1); return estilos[mapas[sid] ?: sid] ?: estilos[sid] ?: "" }
            return ""
        }
        fun extras(pm: Element): Map<String, String> {
            val ed = filho(pm, "ExtendedData") ?: return emptyMap()
            val m = LinkedHashMap<String, String>()
            fun andar(n: Element) { for (d in filhos(n)) {
                when (tag(d)) {
                    "Data" -> if (d.getAttribute("name").isNotEmpty()) m[d.getAttribute("name")] = texto(d, "value")
                    "SimpleData" -> if (d.getAttribute("name").isNotEmpty()) m[d.getAttribute("name")] = d.textContent.trim()
                }
                andar(d)
            } }
            andar(ed)
            return m
        }

        val pontos = mutableListOf<Ponto>(); val linhas = mutableListOf<Linha>(); var poligonos = 0
        fun geometrias(n: Element): List<Element> = filhos(n).flatMap {
            when (tag(it)) {
                "MultiGeometry" -> geometrias(it)
                "Point", "LineString", "LinearRing", "Polygon" -> listOf(it)
                else -> emptyList()
            }
        }
        fun placemark(pm: Element, pasta: String) {
            val nome = texto(pm, "name")
            val ext = extras(pm)
            var desc = limparDescricao(texto(pm, "description"))
            if (desc.isEmpty()) desc = ext.filter { it.value.isNotEmpty() && !it.key.startsWith("wasp_") }
                .entries.joinToString("\n") { "${it.key}: ${it.value}" }
            val tipoWasp = ext["wasp_tipo"].orEmpty().uppercase(Locale.ROOT)
            // M1.5: as linhas do poste que o proprio WaspFiber escreve nao viram observacao
            if (tipoWasp.isNotEmpty()) desc = desc.lines()
                .filter { !it.startsWith("No poste: ") && !it.startsWith("Equipamentos no poste: ") }
                .joinToString("\n").trim()
            var nLinha = 0
            for (g in geometrias(pm)) when (tag(g)) {
                "Point" -> coordenadas(texto(g, "coordinates")).firstOrNull()?.let { (la, lo) ->
                    pontos += Ponto(nome, la, lo, desc, pasta,
                                    if (tipoWasp in Tipos.todos) tipoWasp else adivinharTipo(nome, pasta),
                                    texto(pm, "address").ifEmpty { ext["wasp_endereco"].orEmpty() },
                                    ext["wasp_poste"].orEmpty().trim())
                }
                "LineString", "LinearRing" -> coordenadas(texto(g, "coordinates")).takeIf { it.size >= 2 }?.let {
                    nLinha++
                    linhas += Linha(if (nLinha == 1) nome else "$nome ($nLinha)", it, corDe(pm), desc, pasta)
                }
                else -> poligonos++
            }
        }
        val docEl = if (tag(raiz) == "kml") (filho(raiz, "Document") ?: filho(raiz, "Folder") ?: raiz) else raiz
        fun andar(n: Element, caminho: List<String>) {
            for (f in filhos(n)) when (tag(f)) {
                "Folder", "Document" -> { val nome = texto(f, "name"); andar(f, if (nome.isNotEmpty()) caminho + nome else caminho) }
                "Placemark" -> placemark(f, caminho.joinToString(" / "))
            }
        }
        andar(docEl, emptyList())
        return Lido(texto(docEl, "name"), pontos, linhas, poligonos)
    }

    fun grupos(pontos: List<Ponto>): List<Grupo> = pontos.groupBy { it.pasta }.map { (pasta, lista) ->
        val tipos = lista.map { it.tipo }.filter { it.isNotEmpty() }
        val sugerido = tipos.groupingBy { it }.eachCount().maxByOrNull { it.value }?.key
            ?: adivinharTipo(pasta).ifEmpty { "CTO" }
        Grupo(pasta, lista, sugerido, tipos.toSet().size > 1)
    }

    /** distancia em metros (haversine) */
    fun distanciaM(lat1: Double, lon1: Double, lat2: Double, lon2: Double): Double {
        val f1 = Math.toRadians(lat1); val f2 = Math.toRadians(lat2)
        val df = f2 - f1; val dl = Math.toRadians(lon2 - lon1)
        val a = Math.sin(df / 2).let { it * it } + Math.cos(f1) * Math.cos(f2) * Math.sin(dl / 2).let { it * it }
        return 2 * 6371000.0 * Math.asin(minOf(1.0, Math.sqrt(a)))
    }

    data class PosteConhecido(val id: String, val nome: String, val lat: Double?, val lon: Double?)

    /** M1.5: o poste onde um CEO/CTO/Reserva do KMZ fica: primeiro o nome (wasp_poste),
     *  senao o poste mais perto a ate [raio] metros. "" = nenhum. */
    fun posteDoPonto(p: Ponto, postes: List<PosteConhecido>, raio: Double = RAIO_POSTE_M): String {
        val nome = semAcento(p.poste).trim()
        if (nome.isNotEmpty()) postes.firstOrNull { semAcento(it.nome).trim() == nome }?.let { return it.id }
        var melhor = ""; var menor = raio
        for (q in postes) {
            if (q.lat == null || q.lon == null) continue
            val d = distanciaM(p.lat, p.lon, q.lat, q.lon)
            if (d <= menor) { melhor = q.id; menor = d }
        }
        return melhor
    }

    // ------------------------------------------------------------ escrever
    private fun esc(s: String) = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        .replace("\"", "&quot;")

    fun montarKml(titulo: String, itens: List<ItemDiagrama>, tracados: List<Tracado>): String {
        val sb = StringBuilder()
        sb.append("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<kml xmlns=\"http://www.opengis.net/kml/2.2\">\n<Document>\n")
        sb.append("<name>").append(esc(titulo)).append("</name>\n<description>Exportado do WaspFiber</description>\n")
        for (t in Tipos.todos) sb.append("<Style id=\"wasp-${t.lowercase(Locale.ROOT)}\"><IconStyle><color>${paraKml(CORES[t]!!)}</color>" +
            "<scale>1.1</scale><Icon><href>http://maps.google.com/mapfiles/kml/paddle/wht-blank.png</href></Icon>" +
            "</IconStyle><LabelStyle><scale>0.8</scale></LabelStyle></Style>\n")
        val comLocal = itens.filter { it.lat != null && it.lon != null }
        val titulos = itens.associate { it.id to it.titulo }
        for (t in Tipos.todos + "") {
            val lista = comLocal.filter { if (t.isEmpty()) it.tipo !in Tipos.todos else it.tipo == t }
            if (lista.isEmpty()) continue
            sb.append("<Folder><name>").append(esc(if (t.isEmpty()) "Outros" else Tipos.rotulo(t))).append("</name>\n")
            for (it in lista.sortedBy { it.titulo.lowercase(Locale.ROOT) }) {
                // M1.5: o vinculo com o poste vai no KMZ (e volta ao importar)
                val poste = titulos[it.poste].orEmpty()
                val noPoste = it.noPoste.mapNotNull { id -> titulos[id] }
                val desc = listOf(it.endereco, if (poste.isNotEmpty()) "No poste: $poste" else "",
                                  if (noPoste.isNotEmpty()) "Equipamentos no poste: " + noPoste.joinToString(", ") else "",
                                  it.observacao).filter { s -> s.isNotEmpty() }.joinToString("\n")
                sb.append("<Placemark><name>").append(esc(it.titulo)).append("</name>")
                if (desc.isNotEmpty()) sb.append("<description>").append(esc(desc)).append("</description>")
                if (t.isNotEmpty()) sb.append("<styleUrl>#wasp-${t.lowercase(Locale.ROOT)}</styleUrl>")
                sb.append("<ExtendedData><Data name=\"wasp_tipo\"><value>").append(esc(it.tipo)).append("</value></Data>")
                if (it.endereco.isNotEmpty()) sb.append("<Data name=\"wasp_endereco\"><value>").append(esc(it.endereco)).append("</value></Data>")
                if (poste.isNotEmpty()) sb.append("<Data name=\"wasp_poste\"><value>").append(esc(poste)).append("</value></Data>")
                if (noPoste.isNotEmpty()) sb.append("<Data name=\"wasp_equipamentos\"><value>")
                    .append(esc(noPoste.joinToString(" | "))).append("</value></Data>")
                sb.append("</ExtendedData><Point><coordinates>")
                    .append(String.format(Locale.US, "%.7f,%.7f,0", it.lon, it.lat)).append("</coordinates></Point></Placemark>\n")
            }
            sb.append("</Folder>\n")
        }
        if (tracados.isNotEmpty()) {
            sb.append("<Folder><name>Traçados</name>\n")
            for ((pasta, lista) in tracados.groupBy { it.pasta }) {
                if (pasta.isNotEmpty()) sb.append("<Folder><name>").append(esc(pasta)).append("</name>\n")
                for (tr in lista) {
                    sb.append("<Placemark><name>").append(esc(tr.nome)).append("</name>")
                    if (tr.obs.isNotEmpty()) sb.append("<description>").append(esc(tr.obs)).append("</description>")
                    sb.append("<Style><LineStyle><color>").append(paraKml(tr.cor.ifEmpty { COR_TRACADO }))
                        .append("</color><width>3</width></LineStyle></Style><LineString><tessellate>1</tessellate><coordinates>")
                    sb.append(tr.pontos.joinToString(" ") { (la, lo) -> String.format(Locale.US, "%.7f,%.7f,0", lo, la) })
                    sb.append("</coordinates></LineString></Placemark>\n")
                }
                if (pasta.isNotEmpty()) sb.append("</Folder>\n")
            }
            sb.append("</Folder>\n")
        }
        sb.append("</Document>\n</kml>\n")
        return sb.toString()
    }

    fun kmz(kml: String): ByteArray {
        val saida = ByteArrayOutputStream()
        ZipOutputStream(saida).use { z ->
            z.putNextEntry(ZipEntry("doc.kml")); z.write(kml.toByteArray(Charsets.UTF_8)); z.closeEntry()
        }
        return saida.toByteArray()
    }

    /** linha do KML -> JSON do traçado pro servidor */
    fun tracadoJson(l: Linha): JSONObject = JSONObject().put("nome", l.nome).put("cor", l.cor).put("obs", l.desc)
        .put("pasta", l.pasta).put("pontos", JSONArray(l.pontos.map { JSONArray().put(it.first).put(it.second) }))
}

/** M0.38: linha da cidade (traçado de cabo, rota) vinda de um KML/KMZ */
data class Tracado(val id: String, val nome: String, val cor: String, val obs: String, val pasta: String,
                   val pontos: List<Pair<Double, Double>>) {
    companion object {
        fun lista(a: JSONArray?): List<Tracado> = (0 until (a?.length() ?: 0)).mapNotNull { i ->
            val j = a!!.optJSONObject(i) ?: return@mapNotNull null
            val pts = j.optJSONArray("pontos") ?: return@mapNotNull null
            val pontos = (0 until pts.length()).mapNotNull { k ->
                pts.optJSONArray(k)?.let { p -> p.optDouble(0).takeIf { !it.isNaN() }?.let { la ->
                    p.optDouble(1).takeIf { !it.isNaN() }?.let { lo -> la to lo } } }
            }
            if (pontos.size < 2) null
            else Tracado(j.optString("id"), j.optString("nome"), j.optString("cor"), j.optString("obs"),
                         j.optString("pasta"), pontos)
        }
    }
}
