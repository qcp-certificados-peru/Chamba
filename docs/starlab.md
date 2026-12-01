# Emisión de certificados de Starlab

El portal permite elegir Quality o Starlab antes de cargar documentos. Quality mantiene su conversor y sus opciones actuales. Cada empresa presenta su propia cola y sus resultados; no se permite cambiar de empresa mientras hay archivos pendientes.

## Plantilla y fondo

Starlab admite PDF y libros Excel en formato XLSX o XLSM. Usa la plantilla de certificado, define el área de impresión y guarda los resultados de las fórmulas antes de subir el libro. El portal convierte la copia de impresión sin ejecutar macros. En el formato de calibración de tamices, coloca el QR de consulta en el encabezado superior izquierdo. Los PDF anteriores sin el espacio del QR pueden conservar el comportamiento de añadir una hoja de verificación cuando se elige el fondo original.

El lote conserva el fondo original por defecto. Selecciona **Starlab no acreditado** si los documentos del lote corresponden a ese formato. La marca de agua se dibuja con texto vectorial y respeta la franja azul y verde. El fondo acreditado queda pendiente. La selección del fondo conserva las leyendas del certificado.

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

## Comprobar el destino en Drive

Ejecuta el diagnóstico desde el checkout en un entorno privado que tenga la conexión OAuth y los dos identificadores de carpeta configurados.

```sh
.venv/bin/python scripts/check_drive.py --company starlab
.venv/bin/python scripts/check_drive.py --company starlab --file-id ID_DEL_PDF
```

El primer comando consulta la carpeta, su estado restringido y el permiso para añadir archivos. El segundo comprueba además que el PDF original emitido por el portal pertenece a Starlab y está actualmente en esa carpeta. Usa el identificador que aparece entre `/file/d/` y `/view` en el enlace directo de ese PDF. Ambos comandos hacen consultas de solo lectura.
