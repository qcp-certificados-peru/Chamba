# Starlab: primera etapa

El portal permite elegir Quality o Starlab antes de cargar documentos. Quality mantiene su conversor y sus opciones actuales. Cada empresa presenta su propia cola y sus resultados; no se permite cambiar de empresa mientras hay archivos pendientes.

## Disponible

Starlab admite PDF. Conserva las páginas originales sin añadirles fondos ni modificar sus contenidos y agrega una hoja de verificación con QR. Es una solución provisional hasta validar la plantilla definitiva y la ubicación del QR. El archivo completo se publica como un único PDF con un enlace directo al visor de Drive.

Los PDF de Starlab se emiten en una carpeta independiente usando la conexión existente. No se crean copias ni se modifican documentos emitidos de Quality. Mover el archivo original dentro de la misma cuenta conserva su enlace; hacer una copia y eliminar el original no conserva el QR directo.

La descarga del Excel de enlaces contiene únicamente los documentos emitidos en el lote de Starlab.

## Configuración

Configurar en el entorno privado del servicio:

```text
STARLAB_GOOGLE_DRIVE_FOLDER_ID=<identificador de la carpeta privada de Starlab>
```

Esta variable debe apuntar a una carpeta distinta de la de Quality, accesible para la misma conexión de Drive. No reemplazar las variables existentes de Quality. Si falta el destino de Starlab, su emisión se deshabilita y Quality continúa disponible.

En modo de pruebas `CERTIFICATE_STORAGE_BACKEND=local`, Starlab usa un subdirectorio propio. Las pruebas automatizadas de Drive emplean un transporte simulado y archivos ficticios; no realizan operaciones en una cuenta real.

Ambas empresas comparten el límite existente de trabajos y el turno de emisión de Drive. Seleccionar Quality no solicita la configuración de Starlab, y los recursos nuevos del frontend no incorporan bibliotecas.

## Pendiente

- Revisar el Excel y PDF de ejemplo de Starlab en un entorno de ejecución disponible. No se han validado estos adjuntos.
- Integrar los fondos oficiales acreditado y no acreditado cuando se entreguen. Mientras tanto aparecen como pendientes y nunca se usan los fondos de Quality.
- Validar el conversor Excel de Starlab y la ubicación definitiva del QR antes de habilitar Excel.
- Sustituir la identificación tipográfica provisional por el archivo del logo oficial.

Las verificaciones automáticas cubren el aislamiento de carpetas, la conexión compartida, la conservación visual de las páginas de un PDF ficticio, la lectura de su QR, los errores de configuración y las colas separadas del frontend.
