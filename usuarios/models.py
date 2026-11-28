from datetime import timedelta
import secrets
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

from usuarios.almacen import almacen_chat

ALFABETO_RECUPERACION = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'

RESET_MINUTOS = 15            
RESET_MAX_INTENTOS = 5        
RESET_COOLDOWN_SEGUNDOS = 60  
MAX_DESCRIPCION = 500
MINUTOS_PARA_EDITAR = 15     # tiempo para editar un mensaje del chat


def normalizar_codigo(codigo):
    return ''.join(c for c in (codigo or '').upper() if c.isalnum())


def normalizar_email(email):
    """'' -> None (el campo es unique y nullable) y minúsculas para que la unicidad no dependa del caso."""
    email = (email or '').strip().lower()
    return email or None


class Universidad(models.Model):
    nombre = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.nombre

    @staticmethod
    def cacheadas():
        """Lista de universidades cacheada 24h (cambia muy poco)."""
        from django.core.cache import cache
        universidades = cache.get('universidades_list')
        if universidades is None:
            universidades = list(Universidad.objects.order_by('nombre'))
            cache.set('universidades_list', universidades, 86400)
        return universidades

class UsuarioForoManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault('rol', UsuarioForo.ROL_ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class UsuarioForo(AbstractUser):
    # Roles: todo el que se registra es estudiante. Solo el admin entra al panel de administración
    # (para los demás esa dirección da 404) y decide quién es staff. El staff modera los reportes
    # desde /moderacion/ dentro de UniVoz. is_staff/is_superuser se derivan del rol al guardar.
    ROL_ESTUDIANTE = 'estudiante'
    ROL_STAFF = 'staff'
    ROL_ADMIN = 'admin'
    ROLES = [(ROL_ESTUDIANTE, 'Estudiante'), (ROL_STAFF, 'Staff'), (ROL_ADMIN, 'Admin')]

    universidad = models.ForeignKey(Universidad, on_delete=models.SET_NULL, null=True)
    avatar = models.ImageField(upload_to='avatars/', null=True, blank=True)
    seguidos = models.ManyToManyField('self', symmetrical=False, related_name='seguidores', blank=True)
    # A bloquea a B: ninguno ve el contenido del otro, no se siguen ni se escriben (ver usuarios/bloqueos.py).
    bloqueados = models.ManyToManyField('self', symmetrical=False, related_name='bloqueado_por', blank=True)
    email = models.EmailField(unique=True, blank=True, null=True)
    descripcion = models.TextField(max_length=MAX_DESCRIPCION, blank=True, null=True)
    banner = models.ImageField(upload_to='banners/', null=True, blank=True)
    codigo_recuperacion_hash = models.CharField(max_length=128, blank=True, default='')
    acepto_terminos_fecha = models.DateTimeField(null=True, blank=True)
    acepto_terminos_version = models.CharField(max_length=10, blank=True, default='')

    reset_password_codigo_hash = models.CharField(max_length=128, blank=True, null=True)
    reset_password_expira = models.DateTimeField(blank=True, null=True)
    reset_password_intentos = models.PositiveSmallIntegerField(default=0)

    # Cambio de email pendiente de confirmar con un código enviado a la nueva dirección.
    email_pendiente = models.EmailField(blank=True, null=True)
    email_codigo_hash = models.CharField(max_length=128, blank=True, null=True)
    email_codigo_expira = models.DateTimeField(blank=True, null=True)
    email_codigo_intentos = models.PositiveSmallIntegerField(default=0)

    rol = models.CharField(max_length=12, choices=ROLES, default=ROL_ESTUDIANTE, db_index=True)
    # De dónde llegó al registrarse (Instagram, TikTok, Google, WhatsApp/directo...), para las estadísticas.
    origen = models.CharField(max_length=20, blank=True, default='')
    # “En línea” / “Activo hace...” en el chat (ver usuarios/presencia.py). Si lo apaga, tampoco ve el de los demás.
    mostrar_en_linea = models.BooleanField(default=True)
    # Llamadas de voz entre amigos (usuarios/llamadas.py). Si lo apaga, nadie puede llamarle.
    recibir_llamadas = models.BooleanField(default=True)
    # Tarjeta “Primeros pasos” del tablón (cuentas nuevas): se cerró con la X.
    ocultar_primeros_pasos = models.BooleanField(default=False)
    # Invitaciones (usuarios/invitaciones.py): quién le invitó, y cuándo empezó a “contar” para esa persona (cuando
    # entró varios días distintos: así las cuentas falsas no dan insignias ni puntos).
    invitado_por = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='invitados')
    invitacion_contada = models.DateTimeField(null=True, blank=True, db_index=True)
    # Estilo del carnet y de su página de perfil (usuarios/estilo_carnet.py): sin elegir, como siempre
    carnet_arriba = models.CharField(max_length=10, default='uni', blank=True)
    carnet_patron = models.CharField(max_length=10, default='puntos', blank=True)
    carnet_cuerpo = models.CharField(max_length=10, default='blanco', blank=True)
    carnet_fondo = models.CharField(max_length=10, default='papel', blank=True)
    carnet_fondo_patron = models.CharField(max_length=10, default='liso', blank=True)
    carnet_numeros_juego = models.BooleanField(default=False)
    # Foto de fondo de su página de perfil (pasa por el filtro de imágenes). Se usa si carnet_usa_foto; el color
    # (carnet_fondo) se guarda aparte para volver a él al quitar la foto.
    fondo_foto = models.ImageField(upload_to='fondos_perfil/', null=True, blank=True)
    carnet_usa_foto = models.BooleanField(default=False)
    carnet_fondo_efecto = models.CharField(max_length=10, default='suave', blank=True)

    objects = UsuarioForoManager()

    class Meta(AbstractUser.Meta):
        constraints = [
            # “Cubedube” y “cubedube” serían la misma persona a la vista (y para las @menciones): no se permiten
            # dos nombres que solo cambian en mayúsculas, se cree o se edite la cuenta por donde sea.
            models.UniqueConstraint(Lower('username'), name='username_unico_sin_mayusculas'),
        ]

    def __str__(self):
        return self.username

    def save(self, *args, **kwargs):
        # create_user()/createsuperuser guardan '' si no se da email, lo que choca con unique=True.
        self.email = normalizar_email(self.email)
        # El rol manda: nadie es staff/superusuario de Django si no es admin.
        self.is_staff = self.is_superuser = self.rol == self.ROL_ADMIN
        campos = kwargs.get('update_fields')
        if campos is not None and 'rol' in campos:
            kwargs['update_fields'] = set(campos) | {'is_staff', 'is_superuser'}
        super().save(*args, **kwargs)

    @property
    def es_admin(self):
        return self.is_active and self.rol == self.ROL_ADMIN

    @property
    def puede_moderar(self):
        return self.is_active and self.rol in (self.ROL_STAFF, self.ROL_ADMIN)

    def generar_codigo_recuperacion(self):
        """Genera un código nuevo, guarda solo su hash y devuelve el texto plano (mostrar una sola vez)."""
        crudo = ''.join(secrets.choice(ALFABETO_RECUPERACION) for _ in range(16))
        self.codigo_recuperacion_hash = make_password(crudo)
        self.save(update_fields=['codigo_recuperacion_hash'])
        return '-'.join(crudo[i:i + 4] for i in range(0, 16, 4))

    @property
    def tiene_codigo_recuperacion(self):
        return bool(self.codigo_recuperacion_hash)

    def verificar_codigo_recuperacion(self, codigo):
        if not self.codigo_recuperacion_hash:
            return False
        return check_password(normalizar_codigo(codigo), self.codigo_recuperacion_hash)

    def puede_pedir_codigo_reset(self):
        """False si ya se generó un código hace menos de RESET_COOLDOWN_SEGUNDOS."""
        if not self.reset_password_expira:
            return True
        creado = self.reset_password_expira - timedelta(minutes=RESET_MINUTOS)
        return (timezone.now() - creado).total_seconds() >= RESET_COOLDOWN_SEGUNDOS

    def generar_codigo_reset_password(self):
        codigo = f"{secrets.randbelow(1000000):06d}"
        self.reset_password_codigo_hash = make_password(codigo)
        self.reset_password_expira = timezone.now() + timedelta(minutes=RESET_MINUTOS)
        self.reset_password_intentos = 0
        self.save(update_fields=['reset_password_codigo_hash', 'reset_password_expira', 'reset_password_intentos'])
        return codigo

    def verificar_codigo_reset_password(self, codigo):
        if not self.reset_password_codigo_hash or not self.reset_password_expira:
            return False
        if timezone.now() > self.reset_password_expira:
            return False

        UsuarioForo.objects.filter(pk=self.pk).update(
            reset_password_intentos=models.F('reset_password_intentos') + 1
        )
        self.refresh_from_db(fields=['reset_password_intentos', 'reset_password_codigo_hash', 'reset_password_expira'])

        if not self.reset_password_codigo_hash:
            return False
        if self.reset_password_intentos > RESET_MAX_INTENTOS:
            return False

        return check_password(codigo, self.reset_password_codigo_hash)

    def generar_codigo_cambio_email(self, nuevo_email):
        codigo = f"{secrets.randbelow(1000000):06d}"
        self.email_pendiente = normalizar_email(nuevo_email)
        self.email_codigo_hash = make_password(codigo)
        self.email_codigo_expira = timezone.now() + timedelta(minutes=RESET_MINUTOS)
        self.email_codigo_intentos = 0
        self.save(update_fields=['email_pendiente', 'email_codigo_hash', 'email_codigo_expira', 'email_codigo_intentos'])
        return codigo

    def puede_pedir_codigo_email(self):
        if not self.email_codigo_expira:
            return True
        creado = self.email_codigo_expira - timedelta(minutes=RESET_MINUTOS)
        return (timezone.now() - creado).total_seconds() >= RESET_COOLDOWN_SEGUNDOS

    def confirmar_cambio_email(self, codigo):
        """Si el código es correcto y el email sigue libre, lo aplica. Devuelve True/False."""
        if not self.email_pendiente or not self.email_codigo_hash or not self.email_codigo_expira:
            return False
        if timezone.now() > self.email_codigo_expira:
            return False

        UsuarioForo.objects.filter(pk=self.pk).update(email_codigo_intentos=models.F('email_codigo_intentos') + 1)
        self.refresh_from_db(fields=['email_codigo_intentos'])
        if self.email_codigo_intentos > RESET_MAX_INTENTOS:
            return False
        if not check_password(normalizar_codigo(codigo), self.email_codigo_hash):
            return False
        if UsuarioForo.objects.filter(email__iexact=self.email_pendiente).exclude(pk=self.pk).exists():
            return False

        self.email = self.email_pendiente
        self.cancelar_cambio_email(commit=False)
        self.save(update_fields=['email', 'email_pendiente', 'email_codigo_hash', 'email_codigo_expira', 'email_codigo_intentos'])
        return True

    def cancelar_cambio_email(self, commit=True):
        self.email_pendiente = None
        self.email_codigo_hash = None
        self.email_codigo_expira = None
        self.email_codigo_intentos = 0
        if commit:
            self.save(update_fields=['email_pendiente', 'email_codigo_hash', 'email_codigo_expira', 'email_codigo_intentos'])

    def limpiar_codigo_reset_password(self):
        self.reset_password_codigo_hash = None
        self.reset_password_expira = None
        self.reset_password_intentos = 0
        self.save(update_fields=['reset_password_codigo_hash', 'reset_password_expira', 'reset_password_intentos'])

class Grupo(models.Model):
    """
    Chat de grupo entre amigos (quienes se siguen mutuamente). Sus mensajes son Mensaje con `grupo`
    (y sin destinatario): así tienen fotos privadas, stickers, responder, editar, borrar... como un chat
    normal. Reglas y vistas en usuarios/grupos.py.
    """
    MAX_INTEGRANTES = 50
    MAX_NOMBRE = 40

    nombre = models.CharField(max_length=MAX_NOMBRE)
    foto = models.ImageField(upload_to='grupos/', storage=almacen_chat, blank=True, null=True)  # privada, como las del chat
    creador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    creado = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.nombre


class Integrante(models.Model):
    grupo = models.ForeignKey(Grupo, on_delete=models.CASCADE, related_name='integrantes')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='grupos_integrante')
    admin = models.BooleanField(default=False)
    silenciado = models.BooleanField(default=False)   # sin notificaciones push de este grupo
    desde = models.PositiveBigIntegerField(default=0)  # solo ve los mensajes posteriores a este id (no el historial previo)
    leido_hasta = models.PositiveBigIntegerField(default=0)  # último mensaje del grupo que leyó
    unido = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['unido', 'id']
        constraints = [models.UniqueConstraint(fields=['grupo', 'usuario'], name='integrante_unico')]

    def __str__(self):
        return f'{self.usuario_id} en {self.grupo_id}'


class FondoChat(models.Model):
    """
    Fondo del chat elegido por `usuario`: solo lo ve él. Con `amigo` o `grupo` es el de ese chat; sin
    ninguno de los dos, el de todos sus chats. `preset` es un fondo de UniVoz, 'foto' (su `imagen`) o
    vacío (el de siempre). Ver usuarios/fondos.py.
    """
    MAX_VELO = 80

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='fondos_chat')
    amigo = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    grupo = models.ForeignKey(Grupo, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    preset = models.CharField(max_length=20, blank=True)
    imagen = models.ImageField(upload_to='fondos_chat/', storage=almacen_chat, blank=True, null=True)  # privada
    velo = models.PositiveSmallIntegerField(default=25)  # % de papel encima de la foto, para que se lean los mensajes
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['usuario'], condition=models.Q(amigo__isnull=True, grupo__isnull=True), name='fondo_general_unico'),
            models.UniqueConstraint(fields=['usuario', 'amigo'], condition=models.Q(amigo__isnull=False), name='fondo_amigo_unico'),
            models.UniqueConstraint(fields=['usuario', 'grupo'], condition=models.Q(grupo__isnull=False), name='fondo_grupo_unico'),
        ]

    def __str__(self):
        return f'Fondo de {self.usuario_id}: {self.preset or "predeterminado"}'


class Llamada(models.Model):
    """
    Llamada de voz entre dos amigos (usuarios/llamadas.py). El audio va de navegador a navegador
    (WebRTC, cifrado) y nunca pasa por el servidor; aquí solo queda quién, cuándo y cómo terminó,
    para el registro del chat (“Llamada de 3:24”, “Llamada perdida”).
    """
    SONANDO, EN_CURSO = 'sonando', 'en_curso'
    COMPLETADA, PERDIDA, RECHAZADA, CANCELADA, OCUPADO = 'completada', 'perdida', 'rechazada', 'cancelada', 'ocupado'
    ESTADOS = [(SONANDO, 'Sonando'), (EN_CURSO, 'En curso'), (COMPLETADA, 'Completada'), (PERDIDA, 'Perdida'),
               (RECHAZADA, 'Rechazada'), (CANCELADA, 'Cancelada'), (OCUPADO, 'Ocupado')]
    ACTIVAS = (SONANDO, EN_CURSO)

    llamador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='llamadas_hechas')
    receptor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='llamadas_recibidas')
    estado = models.CharField(max_length=12, choices=ESTADOS, default=SONANDO)
    creada = models.DateTimeField(auto_now_add=True)
    contestada = models.DateTimeField(null=True, blank=True)
    terminada = models.DateTimeField(null=True, blank=True)
    # Los dos navegadores avisan cada pocos segundos mientras hablan: si dejan de hacerlo (pestaña
    # cerrada, sin batería...), la llamada se da por terminada y nadie queda “ocupado” para siempre.
    ultimo_latido = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=['llamador', 'estado'], name='llamada_llamador'),
            models.Index(fields=['receptor', 'estado'], name='llamada_receptor'),
        ]

    def __str__(self):
        return f'Llamada {self.pk}: {self.llamador_id} → {self.receptor_id} ({self.estado})'

    @property
    def duracion(self):
        """Segundos hablando (0 si no llegó a contestarse)."""
        if not self.contestada or not self.terminada:
            return 0
        return max(0, int((self.terminada - self.contestada).total_seconds()))

    def texto_para(self, usuario_id):
        """Lo que dice el registro del chat, según quién lo mire."""
        llamo = usuario_id == self.llamador_id
        if self.estado == self.COMPLETADA:
            m, s = divmod(self.duracion, 60)
            return f'Llamada de voz ({m}:{s:02d})'
        if self.estado == self.RECHAZADA:
            return 'Llamada rechazada' if llamo else 'Rechazaste la llamada'
        if self.estado == self.OCUPADO:
            return 'No contestó: estaba en otra llamada' if llamo else 'Llamada perdida'
        if self.estado in (self.PERDIDA, self.CANCELADA):
            return ('No contestó' if self.estado == self.PERDIDA else 'Llamada cancelada') if llamo else 'Llamada perdida'
        return 'Llamada de voz'

    def perdida_para(self, usuario_id):
        """¿Es una llamada perdida para esta persona? (se pinta en rojo)"""
        return usuario_id == self.receptor_id and self.estado in (self.PERDIDA, self.CANCELADA, self.OCUPADO)


class Mensaje(models.Model):
    remitente = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='mensajes_enviados', on_delete=models.CASCADE, db_index=True)
    # En un chat de dos: a quién va. En un grupo: vacío (va al `grupo`).
    destinatario = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='mensajes_recibidos', on_delete=models.CASCADE, db_index=True,
                                     null=True, blank=True)
    grupo = models.ForeignKey(Grupo, null=True, blank=True, on_delete=models.CASCADE, related_name='mensajes')
    # Aviso del grupo (“Ana creó el grupo”, “Bob salió”): se pinta en gris en el centro, sin opciones.
    es_aviso = models.BooleanField(default=False)
    mensaje_respondido = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='respuestas')
    contenido = models.TextField(null=True, blank=True)
    imagen = models.ImageField(upload_to='chat_imagenes/', storage=almacen_chat, blank=True, null=True)
    imagen2 = models.ImageField(upload_to='chat_imagenes/', storage=almacen_chat, blank=True, null=True)
    imagen3 = models.ImageField(upload_to='chat_imagenes/', storage=almacen_chat, blank=True, null=True)
    imagen4 = models.ImageField(upload_to='chat_imagenes/', storage=almacen_chat, blank=True, null=True)
    # Sticker: uno de "Mis stickers" (sticker) o del paquete de UniVoz (sticker_univoz = su clave).
    sticker = models.ForeignKey('Sticker', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    sticker_univoz = models.CharField(max_length=40, blank=True, default='')
    # Nota de voz (usuarios/audios.py): el audio va al almacén privado, como las fotos del chat. La duración
    # (segundos) y la onda (48 alturas del 1 al 9, calculadas en el teléfono al grabar) se guardan aparte
    # para pintar la burbuja sin descargar el audio.
    audio = models.FileField(upload_to='chat_audios/', storage=almacen_chat, blank=True, null=True)
    audio_duracion = models.PositiveSmallIntegerField(null=True, blank=True)
    audio_onda = models.CharField(max_length=64, blank=True, default='')
    # Publicación enviada por el chat (botón “Enviar” de un hilo). comparte_hilo queda en True aunque el
    # hilo se borre después (hilo_compartido pasa a None): así el chat dice “ya no está disponible”.
    hilo_compartido = models.ForeignKey('foro.Hilo', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    comparte_hilo = models.BooleanField(default=False)
    # Registro de una llamada de voz (“Llamada de 3:24”, “Llamada perdida”): se pinta como tarjeta, sin opciones.
    llamada = models.OneToOneField(Llamada, null=True, blank=True, on_delete=models.SET_NULL, related_name='mensaje')
    fecha_envio = models.DateTimeField(auto_now_add=True, db_index=True)
    leido = models.BooleanField(default=False, db_index=True)
    editado = models.BooleanField(default=False)
    # Eliminado "para todos": se borran texto, fotos y sticker; en el chat queda un aviso.
    eliminado = models.BooleanField(default=False)

    class Meta:
        ordering = ['fecha_envio']
        indexes = [
            # Conversación entre dos usuarios, de la más reciente hacia atrás.
            models.Index(fields=['remitente', 'destinatario', '-fecha_envio'], name='mensaje_conversacion'),
            # Contador de mensajes sin leer (se consulta en cada página y en /estado/).
            models.Index(fields=['destinatario'], condition=models.Q(leido=False), name='mensaje_no_leidos'),
            models.Index(fields=['grupo', '-id'], name='mensaje_grupo'),
        ]

    def __str__(self):
        if self.grupo_id:
            return f"{self.remitente.username} en el grupo {self.grupo_id}"
        return f"{self.remitente.username} a {self.destinatario.username}"

    @property
    def imagenes_lista(self):
        return [img for img in (self.imagen, self.imagen2, self.imagen3, self.imagen4) if img]

    @property
    def duracion_audio(self):
        """“0:12” o “2:05”."""
        s = self.audio_duracion or 0
        return f'{s // 60}:{s % 60:02d}'

    @property
    def alturas_onda(self):
        """Alturas de las rayitas de la onda, en % (de 18 a 100)."""
        return [18 + (int(c) - 1) * 82 // 8 for c in self.audio_onda if c.isdigit() and c != '0']

    @property
    def es_sticker(self):
        return bool(self.sticker_id or self.sticker_univoz)

    @property
    def nombre_sticker(self):
        from usuarios.stickers import NOMBRES_UNIVOZ
        return NOMBRES_UNIVOZ.get(self.sticker_univoz, 'Sticker')

    @property
    def se_puede_editar(self):
        """Solo mensajes con texto y durante los primeros minutos (como en WhatsApp)."""
        return (not self.eliminado and bool(self.contenido) and not self.es_sticker
                and timezone.now() - self.fecha_envio <= timedelta(minutes=MINUTOS_PARA_EDITAR))

    @property
    def resumen(self):
        """Texto corto para respuestas, notificaciones y reportes."""
        if self.eliminado:
            return 'Mensaje eliminado'
        if self.contenido:
            return self.contenido
        if self.es_sticker:
            return 'Sticker'
        if self.comparte_hilo:
            return 'Publicación compartida'
        if self.llamada_id:
            return 'Llamada de voz'
        if self.audio:
            return f'Nota de voz ({self.duracion_audio})'
        return 'Foto' if self.imagen else ''


class Sticker(models.Model):
    """Un sticker de "Mis stickers" (WebP 512×512 con transparencia, ver usuarios/stickers.py)."""
    propietario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='stickers')
    imagen = models.ImageField(upload_to='stickers/', storage=almacen_chat)
    creado = models.DateTimeField(auto_now_add=True)
    # Quitado de "Mis stickers": deja de salir en el panel, pero los mensajes ya enviados lo siguen mostrando.
    oculto = models.BooleanField(default=False)

    class Meta:
        ordering = ['-creado']
        indexes = [models.Index(fields=['propietario', 'oculto', '-creado'], name='sticker_coleccion')]

    def __str__(self):
        return f'Sticker {self.pk} de {self.propietario_id}'


class SuscripcionPush(models.Model):
    """Un navegador o celular que aceptó recibir notificaciones push (Web Push, ver foro/push.py)."""
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='suscripciones_push')
    endpoint = models.URLField(max_length=1000, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    creada = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'Push de {self.usuario}'


class PersonaDescartada(models.Model):
    """“Personas que quizás conozcas”: alguien que el usuario quitó con la X y no debe volver a salirle."""
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='personas_descartadas')
    descartada = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['usuario', 'descartada'], name='descarte_unico')]
