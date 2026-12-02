@echo off
rem ==========================================================================
rem  Gera o mapa de ruas SEM INTERNET do app (Nordeste inteiro): nordeste.map
rem  O app baixa esse arquivo UMA VEZ do servidor WaspFiber (GET /api/mapas/nordeste)
rem  e desenha as ruas sozinho, sem internet. Depois de gerar, copie para o
rem  servidor:   scp nordeste.map servidor@<ip>:waspfiber-mapas/
rem  (o .map fica fora do git: e grande)
rem
rem  Dados: OpenStreetMap via Geofabrik (licenca ODbL, (c) colaboradores do
rem  OpenStreetMap). Ferramentas livres:
rem   - Osmosis 0.49.2  https://github.com/openstreetmap/osmosis/releases
rem   - mapsforge-map-writer 0.21.0 (jar-with-dependencies), Maven Central
rem     (mesma versao do mapsforge que o osmdroid-mapsforge 6.1.20 do app usa)
rem  Precisa de Java 17+ e ~12 GB livres em disco. Leva 1 a 2 horas.
rem
rem  Uso:  gerar_mapa_nordeste.bat <pasta com osmosis-0.49.2 e o .jar> <nordeste.osm.pbf> [saida.map]
rem  O .pbf: https://download.geofabrik.de/south-america/brazil/nordeste-latest.osm.pbf
rem ==========================================================================
setlocal
if "%~2"=="" (
  echo Uso: %~nx0 ^<pasta das ferramentas^> ^<nordeste.osm.pbf^> [saida.map]
  exit /b 1
)
set FERR=%~1
set PBF=%~2
set SAIDA=%~3
if "%SAIDA%"=="" set SAIDA=%~dp0nordeste.map
set JAVA=java
if defined JAVA_HOME set JAVA=%JAVA_HOME%\bin\java

rem As relacoes que o mapa nao desenha (linhas de onibus, limites, regras de
rem transito...) sao as mais lentas de processar: saem antes.
"%JAVA%" -Xmx10g -cp "%FERR%\osmosis-0.49.2\lib\*;%FERR%\mapsforge-map-writer-0.21.0-jar-with-dependencies.jar" ^
  org.openstreetmap.osmosis.core.Osmosis ^
  --read-pbf-fast file="%PBF%" workers=4 ^
  --tag-filter reject-relations type=route,route_master,boundary,restriction,site,associatedStreet,public_transport,street,network,destination_sign,enforcement,waterway,collection ^
  --mapfile-writer file="%SAIDA%" type=hd threads=6 skip-invalid-relations=true ^
    comment="WaspFiber - Nordeste - dados (c) colaboradores do OpenStreetMap (ODbL)"
if errorlevel 1 exit /b 1
echo Pronto: %SAIDA%
