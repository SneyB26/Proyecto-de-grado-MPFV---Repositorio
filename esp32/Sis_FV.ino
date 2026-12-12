#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <TFT_eSPI.h>

// Pantalla del monitoreo fotovoltaico. Muestra el último día procesado en AWS de un sistema
// (GET /latest), con la misma información de la página: estado, energías estimada y real,
// curvas de potencia e indicadores operativos.

TFT_eSPI tft = TFT_eSPI();

// CONFIGURACIÓN WIFI

const char* ssid = "NOMBRE_DE_LA_RED";        // no subir la red ni la clave reales al repositorio
const char* password = "CLAVE_DE_LA_RED";

// API AWS

const char* api_url =
"https://th4jwo005k.execute-api.us-east-2.amazonaws.com/prod/latest";

// SISTEMAS
// El botón BOOT cambia el sistema que se muestra. "" es el sistema de la imagen cargada en la
// Lambda; los demás muestran el último día guardado de ese sistema, aunque su imagen no esté cargada.

const int BOTON = 0;                      // botón BOOT de la placa
const char* VISTAS[] = {"", "local", "usa", "india"};
const int N_VISTAS = 4;
int vista = 0;

struct Sistema {
  const char* device_id;
  const char* nombre;
  bool en_watts;                          // potencia en W (se muestra en kW); USA e India ya vienen en kW
  float hora_inicio;                      // ventana solar de la limpieza
  float hora_fin;
};

const Sistema SISTEMAS[] = {
  {"FV_LOCAL", "UAC Barranquilla", true, 5.5, 18.0},
  {"FV_USA", "USA (PVDAQ)", false, 5.0, 19.0},
  {"FV_INDIA", "India (Kaggle)", false, 6.0, 18.5}
};

// VARIABLES

const int MAX_PUNTOS = 32;                // USA tiene 29 puntos por día; local e India, 26

float curva_real[MAX_PUNTOS];
float curva_estimada[MAX_PUNTOS];
float curva_pronostico[MAX_PUNTOS];
int n_puntos = 0;
bool hay_pronostico = false;

float energia_estimada = 0;
float energia_real = 0;
float indice_desempeno = 0;
float desviacion_sigmas = 0;
float irradiacion = 0;
float energia_manana = 0;
float error_pronostico = 0;
bool hay_error_pronostico = false;
bool evaluado = true;
float perdida_sintetica = 0;

String estado = "";
String limpieza = "";
String mantenimiento = "";
String vida_util = "";
String fecha = "";
String fecha_manana = "";
String mensaje = "Esperando datos de AWS";

const Sistema* sistema = nullptr;

// CONTROL

unsigned long lastUpdate = 0;
unsigned long ultimoBoton = 0;
bool pantalla = true;

// WIFI

void conectarWiFi() {

  WiFi.begin(ssid, password);

  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
  }

}

// TEXTO PARA LA TFT
// La fuente de la pantalla no tiene tildes ni eñes

String sinAcentos(String texto) {

  texto.replace("á", "a");
  texto.replace("é", "e");
  texto.replace("í", "i");
  texto.replace("ó", "o");
  texto.replace("ú", "u");
  texto.replace("ñ", "n");
  texto.replace("Á", "A");
  texto.replace("É", "E");
  texto.replace("Í", "I");
  texto.replace("Ó", "O");
  texto.replace("Ú", "U");
  texto.replace("Ñ", "N");

  return texto;
}

String formatoHora(float hora) {

  int h = (int)hora;
  int m = (int)round((hora - h) * 60);

  char texto[6];
  sprintf(texto, "%02d:%02d", h, m);

  return String(texto);
}

// Factor para mostrar la potencia en kW y la energía en kWh
float escala() {
  return (sistema != nullptr && sistema->en_watts) ? 1 / 1000.0 : 1.0;
}

const Sistema* buscarSistema(String device_id) {

  for (const Sistema& s : SISTEMAS) {
    if (device_id == s.device_id) return &s;
  }

  return nullptr;
}

// OBTENER DATOS AWS

void obtenerDatos() {

  if (WiFi.status() != WL_CONNECTED) {
    mensaje = "Sin WiFi";
    return;
  }

  String url = String(api_url);

  if (strlen(VISTAS[vista]) > 0) {
    url += "?sistema=" + String(VISTAS[vista]);
  }

  HTTPClient http;
  http.begin(url);

  int httpCode = http.GET();

  if (httpCode == 200) {

    String payload = http.getString();

    DynamicJsonDocument doc(15000);

    DeserializationError error = deserializeJson(doc, payload);

    if (error) {
      mensaje = "Respuesta de AWS no valida";
    }
    else if (doc["date"].isNull()) {
      // El sistema elegido todavía no tiene días procesados
      fecha = "";
      sistema = nullptr;
      mensaje = "Sin dias de " + String(strlen(VISTAS[vista]) ? VISTAS[vista] : "este sistema");
    }
    else {

      mensaje = "";
      fecha = doc["date"].as<String>();
      sistema = buscarSistema(doc["device_id"].as<String>());

      energia_estimada = doc["energia_estimada"].as<float>();
      energia_real = doc["energia_real"].as<float>();
      indice_desempeno = doc["indice_desempeño"].as<float>();
      desviacion_sigmas = doc["desviacion_sigmas"].as<float>();
      irradiacion = doc["irradiacion"].as<float>();
      evaluado = doc["evaluado"].as<bool>();
      perdida_sintetica = doc["perdida_sintetica"].as<float>();

      estado = sinAcentos(doc["estado"].as<String>());
      limpieza = sinAcentos(doc["limpieza"].as<String>());
      mantenimiento = sinAcentos(doc["mantenimiento"].as<String>());

      // La vida útil es nula mientras no haya suficientes días sin falla
      vida_util = doc["vida_util_anios"].isNull()
                  ? String("Sin dias suficientes")
                  : String(doc["vida_util_anios"].as<float>(), 1) + " anios";

      // Pronóstico publicado hoy para mañana y error del publicado ayer para hoy
      fecha_manana = doc["fecha_objetivo"].as<String>();
      energia_manana = doc["energia_pronostico_siguiente"].as<float>();
      hay_error_pronostico = !doc["error_energia_pronostico"].isNull();
      error_pronostico = doc["error_energia_pronostico"].as<float>();

      // Curvas del día: real, estimada con el clima del mismo día y pronóstico de ayer
      n_puntos = min((int)doc["potencia_real"].size(), MAX_PUNTOS);
      hay_pronostico = !doc["pronostico_del_dia"].isNull();

      for (int i = 0; i < n_puntos; i++) {

        curva_real[i] = doc["potencia_real"][i].as<float>() * escala();
        curva_estimada[i] = doc["potencia_estimada"][i].as<float>() * escala();
        curva_pronostico[i] = hay_pronostico ? doc["pronostico_del_dia"][i].as<float>() * escala() : 0;

      }

    }

  }
  else {
    mensaje = "Error HTTP " + String(httpCode);
  }

  http.end();

}

// COLOR DEL ESTADO (igual que en la página)

uint16_t colorEstado() {

  if (estado == "Operacion optima") return TFT_GREEN;

  if (estado == "Posible perdida" || estado == "Sobreproduccion") return TFT_YELLOW;

  if (estado == "Requiere inspeccion" || estado == "Sobreproduccion significativa") return TFT_RED;

  // Irradiación insuficiente o sin estimación: el día no se evalúa
  return TFT_LIGHTGREY;
}

// GRAFICAR CURVAS

void dibujarCurva(float* curva, float scaleY, float stepX, int x0, int y0, uint16_t color) {

  for (int i = 0; i < n_puntos - 1; i++) {

    tft.drawLine(
      x0 + i * stepX,
      y0 - curva[i] * scaleY,
      x0 + (i + 1) * stepX,
      y0 - curva[i + 1] * scaleY,
      color
    );

  }

}

void dibujarGrafica() {

  int x0 = 30;
  int y0 = 215;
  int w = 280;
  int h = 120;

  if (n_puntos < 2 || sistema == nullptr) return;

  tft.drawRect(x0, y0 - h, w, h, TFT_WHITE);

  float stepX = w / (float)(n_puntos - 1);

  // Inicio, mitad y fin de la ventana solar del sistema
  int marcas[] = {0, (n_puntos - 1) / 2, n_puntos - 1};

  tft.setTextSize(1);
  tft.setTextColor(TFT_WHITE);

  for (int k = 0; k < 3; k++) {

    int i = marcas[k];
    int x = x0 + i * stepX;
    float hora = sistema->hora_inicio + i * (sistema->hora_fin - sistema->hora_inicio) / (n_puntos - 1);

    tft.drawFastVLine(x, y0 - h, h, TFT_DARKGREY);
    tft.setCursor(constrain(x - 15, 0, 290), y0 + 5);
    tft.print(formatoHora(hora));

  }

  tft.setCursor(5, y0 - h);
  tft.print("kW");

  float max_val = 0.1;

  for (int i = 0; i < n_puntos; i++) {

    if (curva_real[i] > max_val) max_val = curva_real[i];
    if (curva_estimada[i] > max_val) max_val = curva_estimada[i];
    if (hay_pronostico && curva_pronostico[i] > max_val) max_val = curva_pronostico[i];

  }

  tft.setCursor(5, y0 - h + 12);
  tft.print(max_val, 1);

  float scaleY = (h - 2) / max_val;

  if (hay_pronostico) dibujarCurva(curva_pronostico, scaleY, stepX, x0, y0, TFT_ORANGE);
  dibujarCurva(curva_estimada, scaleY, stepX, x0, y0, TFT_CYAN);
  dibujarCurva(curva_real, scaleY, stepX, x0, y0, TFT_GREEN);

  // Leyenda
  tft.setTextColor(TFT_GREEN);
  tft.setCursor(x0, y0 - h - 10);
  tft.print("Real");

  tft.setTextColor(TFT_CYAN);
  tft.setCursor(x0 + 40, y0 - h - 10);
  tft.print("Estimada");

  if (hay_pronostico) {
    tft.setTextColor(TFT_ORANGE);
    tft.setCursor(x0 + 105, y0 - h - 10);
    tft.print("Pronostico de ayer");
  }

  tft.setTextColor(TFT_WHITE);

}

// ENCABEZADO: sistema, fecha y mensajes de conexión

void encabezado() {

  tft.setTextSize(1);
  tft.setTextColor(TFT_WHITE);

  tft.setCursor(10, 6);
  tft.print("Sistema FV - ");
  tft.print(sistema != nullptr ? sistema->nombre : "AWS");

  // Vista elegida con el botón: el sistema cargado en AWS o uno fijo
  tft.setCursor(220, 6);
  tft.print(strlen(VISTAS[vista]) ? VISTAS[vista] : "cargado AWS");

  tft.setCursor(10, 18);
  tft.print(fecha);

  if (perdida_sintetica > 0) {
    tft.setTextColor(TFT_ORANGE);
    tft.printf("  perdida sintetica %.0f %%", perdida_sintetica);
    tft.setTextColor(TFT_WHITE);
  }

  if (mensaje.length() > 0) {
    tft.setTextColor(TFT_YELLOW);
    tft.setCursor(10, 30);
    tft.print(mensaje);
    tft.setTextColor(TFT_WHITE);
  }

}

// PANTALLA PRINCIPAL

void pantallaPrincipal() {

  tft.fillScreen(TFT_BLACK);

  encabezado();

  if (fecha.length() == 0) return;

  tft.setTextSize(2);
  tft.setCursor(10, 42);
  tft.setTextColor(TFT_WHITE);
  tft.print("Estado:");

  // Los estados largos no caben en tamaño 2
  tft.setTextSize(estado.length() > 25 ? 1 : 2);
  tft.setTextColor(colorEstado());
  tft.setCursor(10, 62);
  tft.print(estado);

  tft.setTextSize(1);
  tft.setTextColor(TFT_WHITE);
  tft.setCursor(180, 46);
  tft.printf("Indice: %.1f %%", indice_desempeno);

  dibujarGrafica();

}

// PANTALLA INDICADORES

void pantallaIndicadores() {

  tft.fillScreen(TFT_BLACK);

  encabezado();

  if (fecha.length() == 0) return;

  tft.setTextSize(1);
  tft.setTextColor(TFT_WHITE);

  tft.setCursor(10, 44);
  tft.printf("Energia estimada: %.2f kWh", energia_estimada * escala());

  tft.setCursor(10, 60);
  tft.printf("Energia real    : %.2f kWh", energia_real * escala());

  tft.setCursor(10, 76);
  tft.printf("Irradiacion     : %.2f kWh/m2", irradiacion);

  tft.setCursor(10, 92);
  if (evaluado) {
    tft.printf("Indice desemp.  : %.1f %% (%.1f sigmas)", indice_desempeno, desviacion_sigmas);
  }
  else {
    tft.print("Indice desemp.  : no se evalua (dia nublado)");
  }

  tft.setCursor(10, 112);
  tft.print("Limpieza:");
  tft.setCursor(110, 112);
  tft.print(limpieza);

  tft.setCursor(10, 128);
  tft.print("Mantenimiento:");
  tft.setCursor(110, 128);
  tft.print(mantenimiento);

  tft.setCursor(10, 144);
  tft.print("Vida util:");
  tft.setCursor(110, 144);
  tft.print(vida_util);

  // Pronóstico del día siguiente
  tft.drawFastHLine(10, 162, 300, TFT_DARKGREY);

  tft.setCursor(10, 172);
  tft.print("Error pronostico de ayer:");
  tft.setCursor(170, 172);
  if (hay_error_pronostico) {
    tft.printf("%.1f %%", error_pronostico);
  }
  else {
    tft.print("sin pronostico");
  }

  tft.setCursor(10, 188);
  tft.print("Pronostico " + fecha_manana + ":");
  tft.setCursor(170, 188);
  tft.printf("%.2f kWh", energia_manana * escala());

  tft.setTextColor(TFT_DARKGREY);
  tft.setCursor(10, 222);
  tft.print("BOOT: cambiar sistema");
  tft.setTextColor(TFT_WHITE);

}

// SETUP

void setup() {

  pinMode(21, OUTPUT);
  digitalWrite(21, HIGH);

  pinMode(BOTON, INPUT_PULLUP);

  tft.init();
  tft.setRotation(1);

  conectarWiFi();

  obtenerDatos();

  pantallaPrincipal();

}

// LOOP

void loop() {

  // Botón BOOT: siguiente sistema, con antirrebote de 300 ms
  if (digitalRead(BOTON) == LOW && millis() - ultimoBoton > 300) {

    ultimoBoton = millis();

    vista = (vista + 1) % N_VISTAS;

    tft.fillScreen(TFT_BLACK);
    tft.setTextSize(2);
    tft.setTextColor(TFT_WHITE);
    tft.setCursor(10, 100);
    tft.print("Cargando ");
    tft.print(strlen(VISTAS[vista]) ? VISTAS[vista] : "AWS");

    obtenerDatos();

    pantalla = true;
    pantallaPrincipal();
    lastUpdate = millis();

  }

  if (millis() - lastUpdate > 10000) {

    lastUpdate = millis();

    obtenerDatos();

    pantalla = !pantalla;

    if (pantalla) {
      pantallaPrincipal();
    }
    else {
      pantallaIndicadores();
    }

  }

}
