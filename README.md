# ✦ Evo AI — Desktop & Web Assistant

Asistente de escritorio autónomo para Windows con arquitectura modular limpia, configuración centralizada en [config.json](config.json), **355 acciones reales** del sistema y **7 Suites integradas** bajo la interfaz monocromática **SiloClient**.

## 📁 Estructura del Proyecto

```text
ai_desktop_assistant/
├── main.py                  # Único punto de entrada (Web por defecto o `--desktop`)
├── config.json              # Configuración global centralizada (modelos, APIs, puertos, rutas y suites)
├── run.bat                  # Lanzador directo en Windows
├── requirements.txt         # Dependencias de Python
├── README.md                # Documentación del proyecto
├── data/                    # Persistencia local (routines.json, clipboard_vault.json, focus_sessions.json)
├── evo/                     # Núcleo del asistente
│   ├── config.py            # Cargador y validador de config.json
│   ├── agent.py             # Agente IA (Google AI Studio + OpenRouter + Fast Local Intent Matching)
│   ├── gui.py               # Interfaz gráfica desktop opcional (`python main.py --desktop`)
│   ├── actions/             # Catálogo modular de 355 acciones (core, input, web_tools, suite)
│   └── engines/             # Motores: catalog, vision, routines, studio, debate_export, zenith
└── web/                     # Capa web local y móvil
    ├── server.py            # Servidor FastAPI HTTP (8000) + HTTPS (8443)
    ├── certs/               # Certificados SSL para voz remota segura
    └── templates/index.html # Interfaz SiloClient unificada
```

---

## 🚀 Inicio Rápido

### Opción 1: Con el lanzador directo (Windows)
Haz doble clic sobre el archivo:
```bash
run.bat
```
Se abrirá automáticamente tu navegador predeterminado en **http://127.0.0.1:8000**.

### Opción 2: Desde la terminal
```bash
cd "C:\Users\joker\.gemini\antigravity\scratch\ai_desktop_assistant"
python main.py
```

*(Opcional: Si deseas iniciar la versión de escritorio clásica en ventana de CustomTkinter en lugar de la web, usa `python main.py --desktop`)*.

---

## ✨ Características de la Interfaz Web Local

- **Control Total por Voz en Español (Motor Dual de Voz)**:
  - **Grabador Local PCM + Transcriptor Python**: Captura audio de alta fidelidad desde tu micrófono sin depender de servicios en la nube de Google ni Microsoft (funciona en Chrome, Edge, Brave, Firefox, etc.).
  - **Visualizador de Ondas en Tiempo Real (Canvas + AudioContext)**: Reacciona dinámicamente al volumen de tu voz.
  - **Detección de Silencio Inteligente**: Envía automáticamente la orden tras 1.8 segundos de pausa.
  - **Modo Voz Bidireccional (TTS)**: Botón `🔊 Modo Voz: ON` en la cabecera para que el asistente responda con voz sintetizada natural en español.
  - Botón individual `🔊 Escuchar` en cada mensaje del asistente.
- **Diseño Ultra-Minimalista & Atractivo con Múltiples Temas**:
  - **Selector de Temas Visuales**:
    - 🌑 **Obsidian Deep**: Negro OLED con acentos en azul cian y violeta profundo.
    - 🔮 **Cyberpunk Neon**: Estética neón con acentos eléctricos rosa y cian brillante.
    - ☀️ **Platinum Glass**: Modo claro elegante con efecto de cristal esmerilado.
  - **Orbes Ambientales Animados** con degradados fluidos flotantes y cuadrícula técnica con máscara radial.
  - **Glassmorphism Profundo** con `backdrop-filter: blur(24px)`, bordes translúcidos y sombras suaves.
  - **Meters de Hardware en Vivo**: Monitor en tiempo real de **CPU%** y **RAM%** en la cabecera.
  - **Sonido de Confirmación (Chime)**: Efecto sonoro de confirmación al terminar de procesar acciones complejas.
  - **Exportar Conversación**: Botón `📥 Exportar` para descargar la conversación actual en Markdown estructurado (`.md`).
- **Barra de Categorías Rápidas**: Acceso en 1 clic para Hardware, Velocidad, Passwords, Espacio, Divisas, Captura, Volumen, IP y Git.
- **Drawer Lateral de Catálogo (+280 Acciones Reales)**:
  - Presiona `Ctrl+K` o el botón de acciones para abrir el panel lateral con buscador reactivo al instante y filtros por categoría.
  - Píldoras de acción interactivas y desplegables con JSON formateado, botón de copia rápida y previsualización de capturas o códigos QR.

---

<img width="1919" height="926" alt="image" src="https://github.com/user-attachments/assets/7d397892-ecfe-4ecf-b666-fad1152ee674" />

<img width="1919" height="925" alt="image" src="https://github.com/user-attachments/assets/6d458913-78a0-4def-8d14-ecc25cc3b4d8" />

<img width="1919" height="927" alt="image" src="https://github.com/user-attachments/assets/f4058c0a-01ae-44cd-b03c-f4d6463773d7" />

---

## 📋 Catálogo Completo (281 Acciones Reales en 34 Categorías)

El asistente cuenta con **164 funciones registradas** divididas en 18 categorías especializadas:

---

### 🌐 1. Web Scraping & Extracción (12 Acciones)
| Acción | Descripción | Ejemplo en Lenguaje Natural |
|---|---|---|
| `scrape_extract_links` | Extrae todos los links clasificados en internos y externos | *"Extrae todos los enlaces de https://news.ycombinator.com"* |
| `scrape_extract_tables` | Extrae tablas HTML completas a JSON/Markdown | *"Extrae la tabla de datos de esta página web"* |
| `scrape_extract_images` | Extrae etiquetas `<img>` con src, alt y dimensiones | *"Obtén la lista de imágenes de este artículo"* |
| `scrape_meta_tags` | Extrae metadatos SEO, OpenGraph y Twitter Cards | *"¿Qué etiquetas OpenGraph tiene esta web?"* |
| `scrape_http_headers` | Obtiene cabeceras HTTP, status code y cookies | *"Inspecciona los headers HTTP de google.com"* |
| `scrape_robots_sitemap`| Lee robots.txt y comprueba la existencia de sitemap.xml | *"Revisa el robots.txt de wikipedia.org"* |
| `scrape_rss_feed` | Parsea feeds RSS o Atom con títulos, fechas y enlaces | *"Lee las últimas noticias de este feed RSS"* |
| `scrape_extract_emails` | Rastrea una web y extrae todos los emails del HTML | *"Busca correos de contacto en esta web"* |
| `scrape_download_all_images` | Descarga las imágenes de una web a una carpeta local | *"Descarga las primeras 5 imágenes de este blog"* |
| `scrape_clean_article` | Extrae el cuerpo limpio de un artículo sin publicidad | *"Lee el artículo completo de este enlace sin anuncios"* |
| `scrape_check_dead_links` | Comprueba si hay enlaces rotos (error 404) | *"Audita si hay links rotos en esta página"* |
| `scrape_custom_selector` | Ejecuta cualquier selector CSS en una web | *"Busca los elementos con clase '.product-title'"* |

---

### 🕵️ 2. Google Dorking & Reconocimiento (8 Acciones)
| Acción | Descripción | Ejemplo en Lenguaje Natural |
|---|---|---|
| `dork_filetype_search` | Dork para buscar archivos (pdf, docx, xlsx, env, log) | *"Busca archivos PDF en tesla.com con Google Dork"* |
| `dork_directory_listing` | Dork para directorios abiertos (`intitle:"index of"`) | *"Busca directorios expuestos en este dominio"* |
| `dork_login_portals` | Dork para paneles de login, wp-admin y dashboards | *"Localiza paneles de administración en este sitio"* |
| `dork_exposed_documents` | Dork para documentos clasificados o confidenciales | *"Busca documentos confidenciales expuestos"* |
| `dork_git_env_leaks` | Dork para detectar `.git`, `.env` o volcados SQL | *"Busca si hay archivos .env o backups en este dominio"* |
| `dork_subdomain_discovery` | Dork para descubrir subdominios (`site:*.dominio -www`) | *"Descubre los subdominios de este objetivo"* |
| `dork_pastebin_leaks` | Dork para filtraciones en Pastebin o GitHub Gist | *"Busca si el nombre de mi empresa aparece en Pastebin"* |
| `dork_custom` | Ejecuta cualquier consulta Dork personalizada | *"Ejecuta este dork: intext:password filetype:log"* |

---

### 🔍 3. OSINT & Ciberinteligencia (12 Acciones)
| Acción | Descripción | Ejemplo en Lenguaje Natural |
|---|---|---|
| `osint_whois_lookup` | Consulta Whois oficial vía RDAP (fechas, registrador) | *"Haz un Whois del dominio github.com"* |
| `osint_dns_records` | Resuelve registros A, AAAA, MX, TXT, NS y CNAME | *"¿Cuáles son los servidores de correo MX de google.com?"* |
| `osint_subdomain_crtsh` | Subdominios vía Transparencia de Certificados (crt.sh) | *"Encuentra todos los subdominios de cisco.com en crt.sh"* |
| `osint_ip_geolocation` | Geolocalización profunda de IP (GPS, ASN, ISP, País) | *"Geolocaliza la dirección IP 8.8.8.8"* |
| `osint_http_security_headers` | Audita HSTS, CSP, X-Frame-Options con puntuación | *"Analiza los encabezados de seguridad de esta web"* |
| `osint_ssl_cert_inspect` | Inspecciona validez, emisor y días para expirar de SSL | *"¿Cuándo expira el certificado SSL de este sitio?"* |
| `osint_username_check` | Comprueba si un usuario existe en GitHub, Reddit, Steam | *"Verifica si el usuario 'alexdev' existe en redes"* |
| `osint_email_domain_validate` | Valida sintaxis de email y existencia de servidores MX | *"Comprueba si este correo es válido y tiene MX"* |
| `osint_hash_identifier` | Identifica algoritmo de un hash (MD5, SHA1, SHA256, Bcrypt) | *"¿Qué tipo de hash es e10adc3949ba59abbe56e057f20f883e?"* |
| `osint_user_agent_parser` | Desglosa SO, navegador y motor de un User-Agent | *"Analiza este User-Agent"* |
| `osint_exif_metadata` | Extrae metadatos EXIF ocultos de fotos (cámara, fecha) | *"Extrae los metadatos EXIF de foto.jpg"* |
| `osint_technology_fingerprint` | Detecta CMS, Servidor web, Cloudflare, WordPress | *"¿Qué tecnologías y CMS utiliza este sitio web?"* |

---

### 💻 4. Herramientas Avanzadas de Desarrollador (10 Acciones)
| Acción | Descripción | Ejemplo en Lenguaje Natural |
|---|---|---|
| `dev_port_scan` | Escáner rápido de puertos TCP abiertos | *"Escanea si los puertos 80, 443 o 8080 están abiertos"* |
| `dev_git_status` | Consulta rama y estado de repositorio Git | *"¿Cuál es el estado de mi repositorio Git?"* |
| `dev_git_log` | Muestra commits recientes con autor y mensaje | *"Muéstrame los últimos 5 commits de Git"* |
| `dev_regex_test` | Prueba expresiones regulares con grupos y matches | *"Prueba este regex para validar números de teléfono"* |
| `dev_json_to_csv` | Convierte datos o archivo JSON a CSV | *"Convierte usuarios.json a usuarios.csv"* |
| `dev_csv_to_json` | Convierte archivo CSV a JSON estructurado | *"Convierte datos.csv a formato JSON"* |
| `dev_markdown_to_html` | Transforma texto Markdown en HTML estructurado | *"Convierte mis notas Markdown a HTML"* |
| `dev_minify_code` | Minifica código JSON, CSS o JavaScript | *"Minifica este código JSON"* |
| `dev_generate_fake_data` | Genera Mock data para pruebas (usuarios, emails) | *"Genera datos ficticios para un perfil de usuario"* |
| `dev_cron_explainer` | Explica en español una expresión Cron | *"¿Qué significa la expresión cron '*/10 9 * * 1-5'?"* |

---

### 🖼️ 5. Edición y Procesamiento de Imágenes (6 Acciones)
| Acción | Descripción | Ejemplo en Lenguaje Natural |
|---|---|---|
| `media_image_resize` | Redimensiona imágenes a ancho y alto exactos | *"Redimensiona foto.png a 800x600"* |
| `media_image_convert` | Convierte formato (webp, png, jpg, ico, bmp) | *"Convierte captura.png a formato WEBP"* |
| `media_image_grayscale` | Convierte imagen a blanco y negro | *"Pon esta imagen en escala de grises"* |
| `media_image_rotate` | Rota imagen los grados indicados (90, 180, 270) | *"Rota la foto 90 grados a la derecha"* |
| `media_image_compress` | Comprime JPEG o WEBP reduciendo peso | *"Comprime esta imagen al 70% de calidad"* |
| `media_generate_color_palette` | Extrae paleta de colores dominantes en códigos HEX | *"Extrae la paleta de colores de mi logo"* |

---

### ⚙️ 6. Sistema Windows Avanzado (6 Acciones)
| Acción | Descripción | Ejemplo en Lenguaje Natural |
|---|---|---|
| `sys_service_status` | Consulta estado de un servicio de Windows | *"¿El servicio Spooler de impresión está activo?"* |
| `sys_file_secure_shred` | Tritura y destruye archivos de forma segura | *"Tritura de forma segura el archivo secreto.txt"* |
| `sys_temp_cleanup` | Limpia archivos temporales de Windows (%TEMP%) | *"Limpia los archivos temporales de mi ordenador"* |
| `sys_installed_drivers` | Lista drivers y controladores instalados | *"¿Qué controladores de dispositivos tengo activos?"* |
| `sys_network_adapters` | Lista adaptadores de red y direcciones MAC | *"Muéstrame mis tarjetas de red y su dirección MAC"* |
| `sys_dns_flush` | Vacía la caché DNS (`ipconfig /flushdns`) | *"Vacía y limpia la caché DNS de Windows"* |

---

### 📁 7. Archivos y Carpetas (32 Acciones)
- `file_create`, `file_read`, `file_write`, `file_append`, `file_delete` (con papelera de reciclaje), `file_rename`, `file_copy`, `file_move`, `file_duplicate`, `file_get_info`.
- `file_search_by_name`, `file_search_by_extension`, `file_search_content` (grep), `file_find_recent`, `file_find_large`, `file_find_duplicates`.
- `file_batch_rename`, `file_batch_delete_by_ext`, `file_compress_zip`, `file_extract_zip`, `file_get_hash`, `file_count_lines`, `file_replace_text`.
- `folder_create`, `folder_delete`, `folder_rename`, `folder_list`, `folder_tree`, `folder_get_size`, `folder_clean_empty`, `folder_open_explorer`, `file_select_in_explorer`.

---

### 🖥️ 8. Diagnóstico y Sistema Windows (18 Acciones)
- `sys_get_overview` (CPU, RAM, versión Windows, usuario), `sys_cpu_usage`, `sys_memory_usage`, `sys_disk_usage`.
- `sys_uptime`, `sys_battery_status`, `sys_process_list`, `sys_process_find`, `sys_process_kill_pid`, `sys_process_kill_name`.
- `sys_env_get`, `sys_env_list`, `sys_screen_resolution`, `sys_empty_recycle_bin`, `sys_lock_workstation`, `sys_sleep`, `sys_shutdown`, `sys_shutdown_cancel`.

---

### 🔊 9. Audio y Multimedia (8 Acciones)
- `audio_get_volume`, `audio_set_volume`, `audio_volume_up`, `audio_volume_down`, `audio_mute_toggle`.
- `audio_media_play_pause`, `audio_media_next`, `audio_media_prev`.

---

### 🚀 10. Aplicaciones y Shell (12 Acciones)
- `app_launch` (Spotify, Chrome, VS Code, etc.), `app_open_file_default`, `app_run_cmd`, `app_run_powershell`.
- `app_open_settings`, `app_open_task_manager`, `app_open_control_panel`, `app_open_calculator`, `app_open_notepad`, `app_minimize_all`, `app_list_installed`, `app_get_active_window`.

---

### 📋 11. Portapapeles y Productividad (10 Acciones)
- `clipboard_get_text`, `clipboard_set_text`, `clipboard_clear`, `clipboard_append`.
- `sys_notify`, `sys_speak` (TTS), `sys_beep`, `text_count_stats`, `text_transform`, `text_extract_entities`.

---

### 📸 12. Pantalla y Capturas (6 Acciones)
- `screen_take_screenshot`, `screen_take_screenshot_clipboard`, `screen_take_window_screenshot`.
- `screen_get_cursor_position`, `screen_get_pixel_color`, `screen_list_monitors`.

---

### 🌐 13. Red e Internet (12 Acciones)
- `net_get_local_ip`, `net_get_public_ip`, `net_ping`, `net_dns_lookup`, `net_check_internet`.
- `net_download_file`, `net_web_search`, `net_open_url`, `net_fetch_webpage_text`, `net_wifi_scan`, `net_wifi_current_profile`, `net_active_ports`.

---

### 🧮 14. Utilidades, Fecha y Matemáticas (12 Acciones)
- `util_datetime_now`, `util_calendar_month`, `util_date_diff`, `util_math_eval`, `util_convert_units`.
- `util_generate_password`, `util_generate_uuid`, `util_base64_encode`, `util_base64_decode`, `util_json_format`, `util_hash_text`, `util_qr_generate`.

---

### ⚙️ 15. Automatización y Tareas de Windows (8 Acciones)
- `auto_create_scheduled_task`: Crea tareas programadas en Windows (`schtasks`) con periodicidad diaria, semanal o al iniciar sesión.
- `auto_list_scheduled_tasks`: Consulta tareas programadas activas en el sistema.
- `auto_delete_scheduled_task`: Elimina una tarea programada del Programador de Tareas.
- `auto_list_startup_programs`: Lista programas registrados en el inicio automático de Windows (`HKCU`/`HKLM` Run).
- `auto_add_startup_program`: Añade un ejecutable o script al inicio de Windows.
- `auto_remove_startup_program`: Remueve un programa del arranque automático.
- `auto_create_desktop_shortcut`: Genera un acceso directo `.lnk` en el Escritorio.
- `auto_run_delayed_command`: Ejecuta un comando en segundo plano tras un retardo en segundos sin bloquear.

---

### 📄 16. Conversión y Manipulación de Archivos (8 Acciones)
- `conv_text_to_pdf`: Convierte archivos de texto plano o strings directamente a documentos PDF de alta fidelidad.
- `conv_csv_to_json`: Transforma tablas CSV a arrays de objetos JSON.
- `conv_json_to_csv`: Convierte estructuras JSON a archivos CSV con encabezados.
- `conv_image_resize`: Redimensiona imágenes a resoluciones específicas (ancho/alto) con remuestreo Lanczos.
- `conv_image_to_grayscale`: Convierte cualquier imagen a escala de grises.
- `conv_image_to_png`: Convierte imágenes JPG, WEBP, BMP o GIF a formato PNG estándar.
- `conv_merge_text_files`: Concatena y une múltiples archivos de texto en uno solo.
- `conv_html_to_plain_text`: Extrae y purga todo el texto plano de documentos HTML.

---

### 🌐 17. Red Avanzada y Diagnóstico (8 Acciones)
- `net_speed_test`: Mide la velocidad de descarga en tiempo real (Mbps y MB/s) usando CDNs globales de Cloudflare.
- `net_ping_host`: Envía paquetes ICMP y devuelve estadísticas detalladas de latencia y porcentaje de pérdida.
- `net_traceroute`: Traza la ruta y saltos de red (`tracert`) hasta un servidor o dominio.
- `net_port_scan`: Escanea puertos TCP comunes (80, 443, 22, 21, 3389, 8080, etc.) en un host.
- `net_my_public_ip`: Consulta IP pública, país, ciudad, ISP y organización de la conexión.
- `net_local_ip_info`: Lista detallada de todas las interfaces de red locales con sus IPs IPv4/IPv6 y máscaras.
- `net_check_website_status`: Verifica códigos HTTP de estado (200, 404, 500) y tiempos de respuesta de URLs.
- `net_download_file`: Descarga directa de archivos desde la web a la carpeta de Descargas.

---

### 🪟 18. Gestión de Ventanas y Escritorio (6 Acciones)
- `win_list_open_windows`: Enumera todas las ventanas abiertas en el escritorio con títulos, identificadores `hwnd` y PIDs.
- `win_focus_window`: Trae una ventana al primer plano y le da el foco por coincidencia de título.
- `win_minimize_all`: Minimiza todas las ventanas abiertas instantáneamente (Mostrar Escritorio).
- `win_close_window`: Cierra limpiamente ventanas activas enviando el mensaje `WM_CLOSE`.
- `win_get_active_window`: Obtiene información completa, coordenadas y proceso de la ventana activa actual.
- `win_set_window_title`: Renombra el título visible de una ventana en ejecución.

---

### 🔐 19. Seguridad, Criptografía y Hashes (7 Acciones)
- `sec_generate_password`: Crea contraseñas criptográficamente seguras con longitud y símbolos configurables.
- `sec_hash_file`: Calcula sumas de verificación MD5, SHA1 o SHA256 de archivos en disco.
- `sec_hash_text`: Genera hashes SHA256, MD5 o SHA512 de cadenas de texto.
- `sec_base64_encode`: Codifica texto a Base64.
- `sec_base64_decode`: Decodifica cadenas Base64 a texto legible UTF-8.
- `sec_check_password_strength`: Evalúa la entropía y fortaleza de contraseñas.
- `sec_generate_uuid`: Genera UUIDs v4 únicos.

---

### 📝 20. Procesamiento Avanzado de Texto (8 Acciones)
- `text_word_count`: Conteo exhaustivo de palabras, caracteres, líneas, párrafos y tiempo estimado de lectura.
- `text_find_replace_in_file`: Busca y reemplaza cadenas o fragmentos en archivos de texto con guardado seguro.
- `text_sort_lines`: Ordena alfabéticamente las líneas de un archivo o texto (A-Z o Z-A).
- `text_remove_duplicates`: Elimina líneas duplicadas preservando el orden original.
- `text_extract_emails`: Extrae todas las direcciones de email mediante regex.
- `text_extract_urls`: Extrae todos los enlaces web y URLs de textos o archivos.
- `text_lorem_ipsum`: Genera párrafos de texto simulado Lorem Ipsum.
- `text_compare_files`: Genera un diff unificado entre dos archivos para comparar diferencias línea por línea.

---

### 🧮 21. Matemáticas y Estadísticas (6 Acciones)
- `math_evaluate_expression`: Evaluación matemática segura de expresiones avanzadas (`sqrt`, `sin`, `cos`, `pow`, `log`, etc.).
- `math_unit_convert`: Conversor de unidades físicas (longitud, masa, temperatura, datos).
- `math_statistics`: Cálculo de media, mediana, desviación estándar, mínimos, máximos y sumas.
- `math_base_convert`: Conversión entre bases decimal, binaria, octal y hexadecimal.
- `math_random_number`: Generación de números aleatorios criptoseguros en rangos personalizados.
- `math_percentage_calc`: Cálculo rápido de porcentajes y diferencias relativas.

---

### 📋 22. Portapapeles y Herramientas de Datos (5 Acciones)
- `clip_history_save`: Registra y archiva el contenido del portapapeles con marca temporal en el historial.
- `clip_paste_as_file`: Guarda el texto del portapapeles directamente como un archivo en el Escritorio.
- `data_json_prettify`: Formatea e indenta JSON con sangría estándar.
- `data_xml_prettify`: Formatea e indenta documentos XML.
- `data_yaml_to_json`: Convierte estructuras YAML a JSON válido.

---

### 🖥️ 23. Hardware y Sensores Detallados (8 Acciones)
- `hw_get_gpu_info`: Consulta GPU instalada, memoria VRAM, versión de controlador y fabricante.
- `hw_get_motherboard_bios`: Información de la placa base, fabricante, modelo, número de serie y versión de BIOS.
- `hw_get_ram_slots`: Detalle de cada ranura de memoria RAM (capacidad en GB, velocidad en MHz, fabricante y número de parte).
- `hw_get_storage_smart`: Estado de salud, tipo (NVMe/SATA), tamaño y particiones de discos SSD y HDD.
- `hw_get_connected_devices`: Lista todos los dispositivos USB y periféricos conectados al equipo.
- `hw_get_audio_devices`: Lista altavoces, micrófonos y tarjetas de sonido instaladas.
- `hw_get_printers`: Lista impresoras instaladas y la predeterminada en Windows.
- `hw_get_network_adapters_speed`: Velocidad de enlace negociada (Link Speed en Gbps/Mbps) de adaptadores de red.

---

### 🐙 24. Control de Versiones Git & DevOps (8 Acciones)
- `git_status`: Estado actual de ramas, archivos modificados y pendientes en un repositorio.
- `git_log`: Últimos N commits con hash, autor, fecha relativa y mensaje.
- `git_diff`: Resumen estadístico de cambios no committeados.
- `git_commit`: Realiza un commit agregando todos los cambios con un mensaje explicativo.
- `git_branch_list`: Lista ramas locales y remotas.
- `git_branch_create`: Crea y/o cambia a una rama de trabajo.
- `git_stash`: Guarda o recupera cambios temporales en stash (`push` o `pop`).
- `git_init`: Inicializa un nuevo repositorio Git vacío en una carpeta.

---

### 📦 25. Gestión de Paquetes y Herramientas Dev (8 Acciones)
- `pkg_list_python_packages`: Lista paquetes de Python instalados (`pip list`) con filtro.
- `pkg_check_outdated_python`: Comprueba qué paquetes tienen actualizaciones pendientes.
- `pkg_pip_install`: Instala o actualiza un paquete Python en el entorno local.
- `pkg_pip_uninstall`: Desinstala un paquete de Python.
- `pkg_which_executable`: Encuentra la ruta absoluta de ejecutables en PATH (`where.exe`).
- `pkg_node_npm_version`: Verifica si Node.js y npm están instalados y sus versiones.
- `pkg_winget_search`: Busca programas en el catálogo oficial de Windows Package Manager (`winget`).
- `pkg_winget_list`: Lista aplicaciones instaladas reconocidas por `winget`.

---

### 🌐 26. Web, APIs y Webhooks (8 Acciones)
- `web_http_request`: Cliente HTTP universal (GET, POST, PUT, DELETE) con cabeceras y JSON personalizado.
- `web_discord_webhook`: Envío directo de mensajes o notificaciones a un Webhook de Discord.
- `web_telegram_message`: Envío de mensajes a través de un Bot de Telegram.
- `web_rss_feed_reader`: Lector y parser de titulares de noticias de feeds RSS y Atom.
- `web_check_ssl_cert_expiry`: Comprueba fecha de caducidad y días restantes del certificado SSL de un dominio.
- `web_extract_opengraph_tags`: Extrae metadatos OpenGraph (`og:title`, `og:image`, `og:description`) de URLs.
- `web_test_cors_headers`: Comprueba si un endpoint web tiene cabeceras CORS habilitadas.
- `web_shorten_expand_url`: Resuelve redirecciones y encuentra la URL final detrás de acortadores.

---

### 🔊 27. Audio, Sintetizador y Sonido Avanzado (6 Acciones)
- `snd_play_audio_file`: Reproduce archivos `.mp3` o `.wav` locales en segundo plano.
- `snd_stop_all_audio`: Detiene cualquier reproducción de audio en curso.
- `snd_generate_tone`: Genera y guarda un tono puro en formato WAV a una frecuencia dada (Hz) y duración.
- `snd_list_system_sounds`: Lista sonidos de eventos del sistema Windows.
- `snd_play_system_event_sound`: Reproduce un sonido nativo de Windows (Asterisk, Exclamation, Hand, etc.).
- `snd_record_mic_to_file`: Graba audio directamente del micrófono por N segundos y lo guarda en WAV.

---

### ⚙️ 28. PowerShell & Registro de Windows Avanzado (8 Acciones)
- `ps_run_script_safe`: Ejecuta scripts PowerShell con captura limpia de stdout y stderr.
- `reg_read_key`: Lee valores del Registro de Windows (`HKCU` o `HKLM`).
- `reg_write_string`: Escribe o actualiza valores de cadena en el Registro del usuario.
- `reg_delete_value`: Elimina un valor del Registro en `HKCU`.
- `sys_battery_report_generate`: Genera el informe oficial de batería y ciclos de Windows (`powercfg /batteryreport`) en HTML.
- `sys_energy_report_generate`: Genera un informe de eficiencia energética y consumo (`powercfg /energy`).
- `sys_list_power_plans`: Lista todos los planes de energía disponibles en Windows.
- `sys_set_power_plan`: Cambia el plan de energía activo de Windows por su GUID.

---

### 🔍 29. Búsqueda Avanzada & Forense Local (8 Acciones)
- `search_regex_in_files`: Búsqueda de patrones Regex dentro de archivos en un directorio (grep recursivo).
- `search_find_large_files`: Encuentra los archivos más pesados (> N MB) para liberar espacio.
- `search_find_recent_files`: Encuentra archivos creados o modificados en las últimas N horas.
- `search_duplicate_files_by_hash`: Localiza archivos idénticos duplicados calculando sus hashes SHA256.
- `search_empty_folders`: Lista todas las carpetas vacías en un directorio.
- `search_files_by_extension`: Agrupa y cuenta archivos por extensión con estadísticas de tamaño en MB.
- `file_secure_wipe`: Sobreescribe con pases aleatorios y destruye de forma segura un archivo.
- `file_create_zip_archive`: Comprime archivos o carpetas completas en un archivo `.zip`.

---

### 📝 30. Productividad & Organización Personal (8 Acciones)
- `todo_add_task`: Añade una tarea pendiente a la lista de tareas del asistente.
- `todo_list_tasks`: Consulta tareas pendientes y completadas con prioridad y fecha.
- `todo_complete_task`: Marca una tarea como completada por ID o texto.
- `todo_delete_task`: Elimina una tarea de la lista.
- `notes_create_quick_note`: Crea y guarda una nota rápida en Markdown en la carpeta de Notas.
- `notes_search_notes`: Busca notas por palabra clave en su contenido.
- `notes_list_all`: Lista todas las notas guardadas en la biblioteca.
- `calc_currency_convert`: Conversor de divisas en tiempo real (EUR, USD, GBP, JPY, MXN, etc.) con tipos de cambio en vivo.

---

## ⚙️ Configuración (`config.json`) y Modelos

Toda la configuración global de Evo (claves y endpoints de APIs, modelo por defecto, catálogo de modelos, puertos HTTP/HTTPS, rutas de datos, Visión/Consejo/Debate y parámetros de Modo Música) reside exclusivamente en [config.json](config.json), sin necesidad de archivo `.env`.

Al iniciar Evo, verifica automáticamente si [config.json](config.json) contiene todos los datos esenciales; si faltara alguno, se abre de inmediato un formulario en la interfaz para completarlos y guardarlos de forma automática en [config.json](config.json). También puedes alternar modelos desde la cabecera web o inspeccionar la configuración en vivo vía `GET /api/config`.
