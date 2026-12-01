# Starlab: propuesta de fondo vectorial y QR guiado

El fondo no acreditado reproduce el patrón de referencia más reciente: marca de agua diagonal de texto y franja lateral azul/verde. Se genera como PDF vectorial, sin ampliar un JPG ni reducir la resolución de las letras. No incorpora distintivos de acreditación. **Acreditado — Próximamente** permanece deshabilitado.

El QR se sitúa junto a la indicación impresa en la primera página, incluso cuando aparece arriba. Esta ruta conserva la cantidad de páginas. Si no hay indicación, se mantiene la hoja adicional del proceso anterior y se informa en el resultado. Una indicación ambigua o sin espacio produce un error.

Los archivos se guardan mediante la conexión existente y la variable privada `STARLAB_GOOGLE_DRIVE_FOLDER_ID`. Las pruebas de carpetas usan Drive simulado; no demuestran por sí solas una publicación real en la cuenta empresarial.

Quality conserva sus rutas, conversor, fondos y configuración.

## Comprobaciones y límites

- La suite usa `CERTIFICATE_STORAGE_BACKEND=local` y archivos ficticios.
- La vista de prueba de Actions genera un PDF sin validez y dos páginas de revisión; no usa documentos de clientes.
- El PDF y XLSM de ejemplo adjuntos aún no se han podido abrir: el ordenador de ejecución falló al arrancar.
- Excel/XLSM permanece pendiente. El conversor de Quality no se utiliza para Starlab porque aplica reglas de composición y sellos específicas.
- El patrón vectorial es una propuesta basada en la referencia visual, pendiente de comparar con la plantilla real y de revisar antes de publicarla.
- La ubicación exacta del QR de la plantilla y el guardado real en Drive requieren esas comprobaciones pendientes.
