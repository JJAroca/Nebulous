#!/data/data/com.termux/files/usr/bin/bash
# Instala/actualiza el nodo de voz de Nebulous y los botones de Termux:Widget.
# Uso (con el servidor temporal del PC abierto; ver movil/README.md):
#   export PC_ARCHIVOS=http://IP-DEL-PC:8000
#   curl -o ~/instalar_botones.sh $PC_ARCHIVOS/instalar_botones.sh && bash ~/instalar_botones.sh
set -e
if [ -z "$PC_ARCHIVOS" ]; then
  echo "Falta PC_ARCHIVOS. Ejemplo: export PC_ARCHIVOS=http://192.168.1.20:8000"; exit 1
fi

echo "1/4 Descargando nodo_nebulous.py..."
curl -fsS -o ~/nodo_nebulous.py "$PC_ARCHIVOS/nodo_nebulous.py"

echo "2/4 Direccion del puente..."
if [ ! -s ~/.nebulous_pc ]; then
  # Misma IP que el servidor de archivos, puerto del puente (8765)
  echo "$PC_ARCHIVOS" | sed -E 's#(https?://[^:/]+).*#\1:8765#' > ~/.nebulous_pc
fi
echo "   puente: $(cat ~/.nebulous_pc)"

echo "3/4 Creando botones en ~/.shortcuts ..."
mkdir -p ~/.shortcuts/tasks
rm -f ~/.shortcuts/"Jarvis conversacion" ~/.shortcuts/tasks/Jarvis\ *   # nombres anteriores
cat > ~/.shortcuts/"Nebulous conversacion" <<'EOF'
#!/data/data/com.termux/files/usr/bin/bash
# Abre la terminal con la conversacion completa (Enter = grabar, Enter = enviar).
python ~/nodo_nebulous.py
EOF
cat > ~/.shortcuts/tasks/"Nebulous pregunta" <<'EOF'
#!/data/data/com.termux/files/usr/bin/bash
# Sin terminal: vibra, graba 7 s, el PC responde y el telefono lo lee en voz alta.
python ~/nodo_nebulous.py --boton 7
EOF
cat > ~/.shortcuts/tasks/"Nebulous gaming ON" <<'EOF'
#!/data/data/com.termux/files/usr/bin/bash
python ~/nodo_nebulous.py "activa el modo gaming"
EOF
cat > ~/.shortcuts/tasks/"Nebulous gaming OFF" <<'EOF'
#!/data/data/com.termux/files/usr/bin/bash
python ~/nodo_nebulous.py "desactiva el modo gaming"
EOF
cat > ~/.shortcuts/tasks/"Nebulous estado" <<'EOF'
#!/data/data/com.termux/files/usr/bin/bash
python ~/nodo_nebulous.py estado
EOF
chmod 700 ~/.shortcuts ~/.shortcuts/tasks
chmod 700 ~/.shortcuts/* ~/.shortcuts/tasks/* 2>/dev/null || true

echo "4/4 Comprobando..."
{ [ -s ~/.nebulous_token ] || [ -s ~/.jarvis_token ]; } && echo "   token: OK" || echo "   AVISO: falta ~/.nebulous_token"
command -v termux-microphone-record >/dev/null && echo "   termux-api: OK" || echo "   AVISO: pkg install termux-api"
ls -1 ~/.shortcuts ~/.shortcuts/tasks
echo "Listo. Anade el widget 'Termux:Widget' a la pantalla de inicio (o pulsa refrescar en el)."
