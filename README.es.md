[English](../README.md) | **Español**

# SleeveSync: Automatic Light Show

![SleeveSync](SleeveSync-full.gif)

Luces WLED y OpenRGB que reaccionan a la música, con los colores de la portada.

SleeveSync escucha lo que suena en tu computadora, toma los colores de la portada de la canción y arma el show de luces por vos.

## Funciones

- Efectos que reaccionan al ritmo en tiempo real
- Colores de la portada, detectados al instante
- Efectos según el género, que cambian con cada canción
- Velocidad de los efectos que puede seguir el ritmo de la canción
- Variaciones según el ritmo opcionales: efectos que se superponen cuando suben el ritmo y el volumen, distintos en cada canción y elegidos por vos (pueden destellar)
- Corrección del género de cada canción y efectos editables por género
- Controles de música integrados, con barra de reproducción y volumen
- Atajos de teclado globales
- Varios controladores WLED a la vez, con editor de segmentos
- Compatible con OpenRGB para componentes y periféricos de PC
- Perfiles, grupos de efectos y favoritos por canción
- Soporte opcional de la API de Spotify
- Interfaz en inglés y español (se cambia en *Ajustes*)

## Cómo funciona
![Cómo funciona SleeveSync](SleeveSync-demo.gif)

Guía completa en la [wiki](https://github.com/ElKetemo/SleeveSync/wiki).

## Descarga

1. Descargá `SleeveSync-Setup.exe` desde [Releases](https://github.com/ElKetemo/SleeveSync/releases).
2. Ejecutalo. Si aparece "Windows protegió su PC", tocá **Más información → Ejecutar de todas formas** (el instalador no está firmado).

No hace falta tener Python.

## Qué necesitás

- Windows
- Un controlador [WLED](https://install.wled.me) en tu red, u [OpenRGB](https://openrgb.org), o ambos

### WLED

En *Config → LED Preferences* configurá la cantidad de LEDs y el límite de corriente. En *Config → Sync Interfaces* dejá activado **Receive UDP realtime**. Después agregá la IP del controlador en SleeveSync.

### OpenRGB

Iniciá el **SDK Server** en OpenRGB y activá OpenRGB en SleeveSync.

## Spotify (opcional)

La canción y su portada se detectan desde Windows, así que no es necesario. Usalo si eso no te funciona o si preferís los colores y el género de Spotify. Requiere Spotify Premium.

1. Creá una aplicación en el [panel de desarrolladores de Spotify](https://developer.spotify.com/dashboard).
2. Agregá `http://127.0.0.1:8888/callback` como Redirect URI y activá **Web API**.
3. Pegá tu **Client ID** en los ajustes de SleeveSync.

## Ejecutar desde el código

Requiere Python 3.10 o superior.

    pip install -r requirements.txt
    python src/app.pyw

El código contempla Linux y macOS, pero no están probados. macOS necesita un dispositivo de audio virtual como BlackHole.

Para generar el `.exe` y el instalador en Windows, instalá [Inno Setup 6](https://jrsoftware.org/isdl.php) y ejecutá `packaging\build.bat`.

## Consumo de recursos

A continuación se muestra el uso de recursos esperado con el programa ejecutándose en segundo plano, los efectos habilitados y la respuesta reactiva activa.

**Hardware de referencia:** AMD Ryzen 5 5500

| Proceso | CPU | Memoria (RAM) | GPU | Red | Disco |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `SleeveSync.exe` | 0,1% | 71,3 MB | 0% | 0 Mbps | 0 MB/s |
| `engine.exe` | 0,6% | 44,3 MB | 0% | 0,2 Mbps | 0 MB/s |
| **Total aproximado** | **0,7%** | **115,6 MB** | **0%** | **0,2 Mbps** | **0 MB/s** |

## Aviso

Algunos efectos tienen destellos rápidos (grupo *Destellos*, excluido de la selección automática). Las variaciones según el ritmo opcionales también pueden destellar. Usalos con cuidado si hay personas sensibles a las luces intermitentes.

## Licencia

[GPL-3.0](../LICENSE)

## Aviso legal

SleeveSync es un proyecto independiente. No está afiliado, avalado ni patrocinado por WLED, OpenRGB ni Spotify. Todos los nombres y marcas pertenecen a sus respectivos dueños.
