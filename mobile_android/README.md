# Tracto Pulso — App Android (`mobile_android/`)

Aplicación Android nativa (Kotlin + AndroidX WebView) diseñada para llevar **todos los módulos de TRACTO PULSO** en el celular Android, conectada al servidor FastAPI de tu oficina (Cloudflare Tunnel, ngrok o red LAN).

## Qué incluye
- **Acceso al 100% de los 23 módulos del sistema** (Tablero General, Metas/Velocímetros, Rentabilidad, Clientes Pareto, Almacén, Stock Live, Órdenes de Compra, Tránsito, Precios IA, Equivalencias ML, RBAC y Pulso IA con voz neural).
- **Gestor inteligente de túneles (`ConnectionActivity`)**:
  - Guarda tu URL activa y tus últimas 6 conexiones (para alternar en 1 toque entre el túnel `trycloudflare.com`, `ngrok` o tu IP de oficina `http://192.168.x.x:5050`).
  - **Pegado inteligente**: si copias un mensaje completo de WhatsApp/Telegram que incluye el enlace de Cloudflare/ngrok, el botón **Pegar enlace** extrae automáticamente la URL y prueba `/api/health`.
  - **Deep link**: abrir `tractopulso://connect?url=https://tu-tunel.trycloudflare.com` en el celular actualiza el servidor y entra directo.
  - Envía automáticamente el encabezado `ngrok-skip-browser-warning: true` para saltar la pantalla intermedia de ngrok.
- **Descargas y PDFs nativos**: intercepta las descargas `blob:` del navegador (Facturas PDF SUNAT, PDFs de Órdenes de Compra y reportes Excel `.xlsx` / `.csv`), los guarda en `Descargas/TractoPulso/` y ofrece abrirlos al instante.
- **Pulso IA con voz y micrófono**: permite reproducción de voz neural sin bloqueos y solicita permiso de micrófono (`RECORD_AUDIO`) cuando lo usas.
- **Recuperación si cambia el túnel**: si Cloudflare/ngrok se reinició, muestra una pantalla limpia con **Reintentar** y **Cambiar URL del túnel** (y desde el menú lateral siempre tienes **Cambiar Servidor / Túnel**).

## Cómo instalar el APK en tu celular Android
1. Copia el archivo **`TractoPulso-v1.0.0.apk`** a tu celular (por WhatsApp, Telegram, Google Drive o cable USB).
2. Toca el archivo en el celular y, si Android lo solicita, habilita **"Instalar apps de orígenes desconocidos"** para el gestor de archivos / WhatsApp.
3. Abre **Tracto Pulso**, pega tu enlace de Cloudflare (`https://xxxx.trycloudflare.com`), ngrok o IP local de tu PC (`http://<IP_OFICINA>:5050`), pulsa **Probar /health** y luego **Entrar a Tracto Pulso**.

## Cómo compilar nuevamente el APK
Requisitos: JDK 17/21, Android SDK (`compileSdk 35`) y Gradle 8.8+.

```bash
cd mobile_android
gradle assembleRelease
```

El APK compilado queda en:
`mobile_android/app/build/outputs/apk/release/app-release.apk`
