from app_embudo.core.settings import settings

BASE_DIR = settings.base_dir
DB_CACHE = settings.db_cache
DB_CONFIG = settings.db_config
BACKUP_DIR = settings.backup_dir
META_XLSX = settings.meta_xlsx
SYNC_SCRIPT = settings.sync_script
VELOCIMETRO_SCRIPT = settings.velocimetro_script

DIAS_VIGENCIA_COT = 15
PORT = settings.port

DASH_USER = settings.dash_user
DASH_PWD = settings.dash_pwd
ADMIN_PIN = settings.admin_pin

ASESORES_REPUESTOS = {
    "575": {"nombre": "Luis Quispe", "c_vendedor": "C_575", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO"},
    "895": {"nombre": "Carlos Saguanay Cruz", "c_vendedor": "C_895", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO"},
    "869": {"nombre": "Nuria Azpilcueta Martinez", "c_vendedor": "C_869", "zona": "Ate", "ubi": "CENTRO", "estado": "INACTIVO"},
    "576": {"nombre": "Deybi Lopez", "c_vendedor": "C_576", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO"},
    "069": {"nombre": "Felipe Valladares", "c_vendedor": "C_069", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO"},
    "449": {"nombre": "Sergio Trillo", "c_vendedor": "C_449", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO"},
    "288": {"nombre": "Manuel Mendez", "c_vendedor": "C_288", "zona": "Trujillo", "ubi": "NORTE", "estado": "INACTIVO"},
    "896": {"nombre": "Sergio Cervantes Nunez", "c_vendedor": "C_896", "zona": "Arequipa", "ubi": "SUR", "estado": "ACTIVO"},
    "010": {"nombre": "Carlos Malpartida", "c_vendedor": "C_010", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO"},
    "361": {"nombre": "Gladys Sanchez", "c_vendedor": "C_361", "zona": "Trujillo", "ubi": "NORTE", "estado": "ACTIVO"},
    "021": {"nombre": "Javier Solis", "c_vendedor": "C_021", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO"},
    "877": {"nombre": "Firo Valdivia llerena", "c_vendedor": "C_877", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO"},
    "890": {"nombre": "Donny Guillen Postigo", "c_vendedor": "C_890", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO"},
    "042": {"nombre": "Raul Luperdi", "c_vendedor": "C_042", "zona": "Trujillo", "ubi": "NORTE", "estado": "ACTIVO"},
    "569": {"nombre": "Manuel Zamora", "c_vendedor": "C_569", "zona": "Chiclayo", "ubi": "NORTE", "estado": "ACTIVO"},
    "296": {"nombre": "William Campos Tuanama", "c_vendedor": "C_296", "zona": "Ate", "ubi": "CENTRO", "estado": "INACTIVO"},
    "461": {"nombre": "Eduardo Javier Valdiviezo Nima", "c_vendedor": "C_461", "zona": "Arequipa", "ubi": "SUR", "estado": "ACTIVO"},
    "882": {"nombre": "Gonzalo Bejarano Alvarez", "c_vendedor": "C_882", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO"},
    "401": {"nombre": "Melissa de Flor Calsina", "c_vendedor": "C_401", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO"},
    "163": {"nombre": "Carlos Larco Chilo", "c_vendedor": "C_163", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO"},
    "808": {"nombre": "Jorge Sardon Vasquez", "c_vendedor": "C_808", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO"},
    "419": {"nombre": "Jorge Luis Angel Aquino", "c_vendedor": "C_419", "zona": "Trujillo", "ubi": "NORTE", "estado": "INACTIVO"},
    "799": {"nombre": "Edgar Taboada", "c_vendedor": "C_799", "zona": "Ate", "ubi": "CENTRO", "estado": "INACTIVO"},
    "831": {"nombre": "Henry Bryan Payano Chavez", "c_vendedor": "C_831", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO"},
    "870": {"nombre": "Franz Perez Concha", "c_vendedor": "C_870", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO"},
    "001": {"nombre": "OFICINA LIMA", "c_vendedor": "C_001", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO"},
    "941": {"nombre": "Freddy Alarcon Baldeon", "c_vendedor": "C_941", "zona": "Ayacucho", "ubi": "CENTRO", "estado": "ACTIVO"},
    "942": {"nombre": "Rene Ticona Coila", "c_vendedor": "C_942", "zona": "Arequipa", "ubi": "SUR", "estado": "ACTIVO"},
    "999": {"nombre": "Nuevo", "c_vendedor": "C_999", "zona": "Trujillo", "ubi": "NORTE", "estado": "ACTIVO"},
    "946": {"nombre": "Astrid Garrido Arizola", "c_vendedor": "C_946", "zona": "Piura", "ubi": "NORTE", "estado": "ACTIVO"},
    "947": {"nombre": "Jose Maco Sanchez", "c_vendedor": "C_947", "zona": "Trujillo", "ubi": "NORTE", "estado": "INACTIVO"},
    "030": {"nombre": "OFICINA AREQUIPA", "c_vendedor": "C_030", "zona": "Arequipa", "ubi": "SUR", "estado": "ACTIVO"},
}

COTIZADORES_NOMBRES = {
    "LAQUINO": "Luis Aquino",
    "EVELASQUEZ": "Edson Velasquez",
    "JSOLIS": "Javier Solis",
    "LQUISPE": "Luis Quispe",
    "DLOPEZ": "Deybi Lopez",
    "CSAGUANAY": "Carlos Saguanay Cruz",
    "STRILLO": "Sergio Trillo",
    "GSANCHEZ": "Gladys Sanchez",
    "EVALDIVIEZ": "Eduardo Valdiviezo Nima",
    "FVALLADAR": "Felipe Valladares",
    "EMALPART": "Carlos Malpartida",
    "FVALLADARE": "Felipe Valladares",
    "CMALPARTID": "Carlos Malpartida",
    "MZAMORA": "Manuel Zamora",
    "RTICONA": "Rene Ticona Coila",
    "SCERVANTES": "Sergio Cervantes Nunez",
    "AGARRIDO": "Astrid Garrido Arizola",
    "JMACO": "Jose Maco Sanchez",
    "FALARCON": "Freddy Alarcon Baldeon",
    "RLUPERDI": "Raul Luperdi",
    "WCAMPOS": "William Campos Tuanama",
}
