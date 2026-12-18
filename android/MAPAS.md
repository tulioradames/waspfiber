# Mapas no WaspFiber para Android

A tela de cidade e o editor de traçados usam o Maps SDK for Android no modo nativo padrão. A camada de ruas corresponde a `MAP_TYPE_NORMAL`. O botão de satélite alterna para `MAP_TYPE_HYBRID`. O app de Windows segue com a implementação anterior.

O WaspFiber desenha os ícones, cabos e traçados com marcadores comuns e polilinhas. A busca usa os registros da cidade. O GPS é o do Android, a metragem é calculada no aparelho e a navegação continua por aplicativo externo.

## Credencial de compilação

O Gradle lê a variável de ambiente `WASPFIBER_MAPS_KEY` do release ou, na ausência dela, a propriedade de mesmo nome em `GRADLE_USER_HOME/waspfiber-maps.properties`. No Windows, o diretório padrão é `%USERPROFILE%\.gradle`. O debug usa uma chave separada e opcional, `WASPFIBER_MAPS_DEBUG_KEY`, para o pacote `com.waspfiber.app.teste`.

A chave do release deve ser restrita a **Maps SDK for Android**, ao pacote `com.waspfiber.app` e ao SHA-1 do certificado que assina o APK distribuído. A chave de cliente vai no manifesto do APK. As restrições no Google Cloud são necessárias mesmo quando a chave fica fora do Git. Em outra máquina ou no CI, configure a variável no ambiente de build antes de compilar. Nunca coloque seu valor em um arquivo versionado ou nos logs.

Em cópias do projeto no OneDrive, o Gradle grava os artefatos do módulo em `GRADLE_USER_HOME/waspfiber-builds/<id>/app` para evitar a sincronização dos manifestos e do APK. Consulte `gradlew.bat :app:properties --property buildDir` para ver a pasta exata. O APK fica em `outputs/apk/release/app-release.apk` dentro dela. Nas demais pastas continua valendo `android/app/build`.

O `gradlew.bat` também mantém o histórico das tarefas de projetos no OneDrive em `%USERPROFILE%\.gradle\waspfiber-builds\cache`. Ao usar outro iniciador, configure `--project-cache-dir` em uma pasta local privada ou use uma cópia de trabalho sem sincronização.

## Funcionamento e custo

- A [tabela do Google](https://developers.google.com/maps/billing-and-pricing/pricing) classifica o Maps SDK padrão como gratuito e ilimitado. A [documentação do SDK](https://developers.google.com/maps/documentation/android-sdk/usage-and-billing) exige faturamento ativo. O serviço pode recusar acesso sem esse vínculo, mesmo que funcione em um teste.
- Este build não usa [Map ID](https://developers.google.com/maps/documentation/android-sdk/map-ids/mapid-over), estilos em nuvem, marcadores avançados, Street View, Places, Routes ou Map Tiles API.
- Se o telefone não tiver Play Services disponível ou se faltar a chave, o app usa a base anterior. Se o primeiro mapa não terminar de carregar em primeiro plano (25 segundos para ruas, 45 para satélite), o app volta à base anterior. Use **Mais → Atualizar** para tentar o Google Maps de novo ou reabra o mapa após cinco minutos.
- Sem internet, o mapa de ruas baixado no WaspFiber continua sendo o Mapsforge com dados do OpenStreetMap. Baixe a região antes de ir a campo. Sem um arquivo local, os registros continuam visíveis, mas o fundo pode não aparecer.
- O app usa uma base por vez. Os downloads e o KMZ não incluem imagens do Google. Use os dados próprios da rede e os levantamentos de campo, respeitando as [políticas do Google Maps](https://developers.google.com/maps/documentation/android-sdk/policies).

## Verificação do APK

Na pasta `android`, execute `gradlew.bat :app:testDebugUnitTest :app:assembleRelease` com a assinatura configurada. Para testes com o servidor de demonstração, o parâmetro `-PservidorTeste=http://10.0.2.2:8799` aponta o emulador para o servidor local. Gere novamente sem esse parâmetro antes de distribuir.

Confira a marca do Google no mapa, a troca entre ruas e satélite, os cartões dos equipamentos, o cadastro por toque e a edição do cabo. Simule uma queda e uma volta de rede durante a edição para verificar pontos, distância e enquadramento.
