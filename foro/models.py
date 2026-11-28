import uuid

from django.conf import settings
from django.db import models
from django.db.models import Count, Exists, IntegerField, OuterRef, Prefetch, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone

from usuarios.bloqueos import ids_bloqueo
from usuarios.almacen import almacen_chat
from usuarios.models import MINUTOS_PARA_EDITAR, Mensaje, Universidad


class HiloQuerySet(models.QuerySet):
    def con_conteos(self, usuario=None):
        """
        Añade conteo_respuestas (solo activas), conteo_envios (personas distintas que lo enviaron por
        el chat: el número del avioncito) y les_gusta_al_usuario, en la misma consulta.
        """
        envios = (Mensaje.objects.filter(hilo_compartido=OuterRef('pk')).order_by()
                  .values('hilo_compartido').annotate(n=Count('remitente', distinct=True)).values('n'))
        qs = self.select_related('universidad', 'autor').annotate(
            conteo_respuestas=Count('respuestas', filter=Q(respuestas__activo=True), distinct=True),
            conteo_envios=Coalesce(Subquery(envios, output_field=IntegerField()), 0),
        )
        if usuario is not None and usuario.is_authenticated:
            qs = qs.annotate(
                les_gusta_al_usuario=Exists(
                    Hilo.likes.through.objects.filter(hilo_id=OuterRef('pk'), usuarioforo_id=usuario.pk)
                ),
                mi_voto_encuesta=Subquery(
                    VotoEncuesta.objects.filter(encuesta__hilo_id=OuterRef('pk'), usuario_id=usuario.pk).values('opcion_id')[:1]
                ),
            )
        return qs.con_encuesta()

    def con_encuesta(self):
        """La encuesta del hilo (si tiene) con sus opciones y votos: una consulta más solo si hay encuestas."""
        return self.select_related('encuesta').prefetch_related(
            Prefetch('encuesta__opciones', queryset=OpcionEncuesta.objects.annotate(n_votos=Count('votos')).order_by('orden'))
        )

    def visibles_para(self, usuario):
        """Hilos activos que el usuario no ha reportado, sin los de usuarios bloqueados."""
        qs = self.filter(activo=True, autor__isnull=False)  # sin autor, la tarjeta no podría enlazar su perfil
        if usuario is not None and usuario.is_authenticated:
            qs = qs.exclude(
                Exists(Hilo.reportes.through.objects.filter(hilo_id=OuterRef('pk'), usuarioforo_id=usuario.pk))
            )
            bloqueados = ids_bloqueo(usuario)
            if bloqueados:
                qs = qs.exclude(autor_id__in=bloqueados)
        return qs


class Hilo(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True, db_index=True)
    titulo = models.CharField(max_length=200)
    contenido = models.TextField(max_length=500)
    imagen = models.ImageField(upload_to='hilos/imagenes/', blank=True, null=True)
    imagen2 = models.ImageField(upload_to='hilos/imagenes/', blank=True, null=True)
    imagen3 = models.ImageField(upload_to='hilos/imagenes/', blank=True, null=True)
    imagen4 = models.ImageField(upload_to='hilos/imagenes/', blank=True, null=True)
    likes_count = models.IntegerField(default=0)
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    universidad = models.ForeignKey(Universidad, on_delete=models.CASCADE, null=True, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True, db_index=True)
    ultima_actividad = models.DateTimeField(default=timezone.now, db_index=True) 
    activo = models.BooleanField(default=True)
    # Lo ocultó la suspensión de su autor (usuarios/suspension.py): al reactivar la cuenta vuelve a verse.
    # Lo ocultado por un reporte o por el equipo no lleva esta marca y sigue oculto.
    oculto_por_suspension = models.BooleanField(default=False)
    # “🎭 Anónimo de <universidad>”: nadie ve quién lo publicó (ni en el tablón, ni en su carnet, ni en
    # los avisos en vivo); el equipo de moderación sí, si lo reportan. Ver foro/anonimo.py.
    anonimo = models.BooleanField(default=False)

    reportes = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='hilos_reportados', blank=True)
    likes = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='hilos_likes', blank=True )

    objects = HiloQuerySet.as_manager()

    class Meta:
        ordering = ['-ultima_actividad']
        indexes = [
            # Feed filtrado por universidad (el feed general usa la clave primaria).
            models.Index(fields=['universidad', '-id'], condition=models.Q(activo=True), name='hilo_uni_recientes'),
        ]

    def __str__(self):
        return self.titulo

    @property
    def imagenes_lista(self):
        """Las imágenes que tiene el hilo, en orden (para mosaicos y galerías)."""
        return [img for img in (self.imagen, self.imagen2, self.imagen3, self.imagen4) if img]

class RespuestaQuerySet(models.QuerySet):
    def visibles_para(self, usuario):
        """Comentarios activos que el usuario no ha reportado, sin los de usuarios bloqueados."""
        qs = self.filter(activo=True, autor__isnull=False)
        if usuario is not None and usuario.is_authenticated:
            qs = qs.exclude(Exists(Reporte.objects.filter(respuesta_id=OuterRef('pk'), reportante_id=usuario.pk)))
            bloqueados = ids_bloqueo(usuario)
            if bloqueados:
                qs = qs.exclude(autor_id__in=bloqueados)
        return qs


class Encuesta(models.Model):
    """Encuesta de un hilo: la pregunta es el texto del hilo; de 2 a 6 opciones; un voto por persona."""
    DURACIONES = {1: '1 día', 3: '3 días', 7: '1 semana'}
    MIN_OPCIONES, MAX_OPCIONES, MAX_TEXTO_OPCION = 2, 6, 80  # los formularios leen MAX_OPCIONES (data-max)

    hilo = models.OneToOneField(Hilo, on_delete=models.CASCADE, related_name='encuesta')
    cierra = models.DateTimeField()

    @property
    def abierta(self):
        return timezone.now() < self.cierra

    def __str__(self):
        return f'Encuesta del hilo {self.hilo_id}'


class OpcionEncuesta(models.Model):
    encuesta = models.ForeignKey(Encuesta, on_delete=models.CASCADE, related_name='opciones')
    texto = models.CharField(max_length=80)
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['orden']

    def __str__(self):
        return self.texto


class VotoEncuesta(models.Model):
    """Voto anónimo para los demás: nadie ve quién votó qué."""
    encuesta = models.ForeignKey(Encuesta, on_delete=models.CASCADE, related_name='votos')
    opcion = models.ForeignKey(OpcionEncuesta, on_delete=models.CASCADE, related_name='votos')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='votos_encuestas')
    fecha = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['encuesta', 'usuario'], name='un_voto_por_encuesta')]


class Respuesta(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True, db_index=True)
    contenido = models.TextField()
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    hilo = models.ForeignKey(Hilo, on_delete=models.CASCADE, related_name='respuestas')
    respuesta_padre = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='respuestas_hijas')
    fecha_creacion = models.DateTimeField(auto_now_add=True, db_index=True)
    activo = models.BooleanField(default=True) 
    # Lo ocultó la suspensión de su autor (usuarios/suspension.py): al reactivar la cuenta vuelve a verse.
    # Lo ocultado por un reporte o por el equipo no lleva esta marca y sigue oculto.
    oculto_por_suspension = models.BooleanField(default=False)
    likes = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='respuestas_likeadas', blank=True)  
    # Adjuntos (foro/adjuntos_respuesta.py): una foto, o un sticker. Las fotos pasan por el filtro de imágenes.
    # El sticker es uno del paquete de UniVoz (static/stickers/<clave>.webp) o una COPIA pública de uno de
    # “Mis stickers” (esos viven en el almacén privado del chat y las respuestas se pueden leer sin cuenta).
    imagen = models.ImageField(upload_to='respuestas/', null=True, blank=True)
    sticker_univoz = models.CharField(max_length=20, blank=True, default='')
    sticker_imagen = models.ImageField(upload_to='stickers_respuestas/', null=True, blank=True)
    # Su autor la puede editar los primeros MINUTOS_PARA_EDITAR (15, como el chat): así no se cambia lo dicho
    # después de que otros le dieron like o le respondieron. Queda la marca “editado”.
    editado = models.BooleanField(default=False)

    objects = RespuestaQuerySet.as_manager()

    @property
    def se_puede_editar(self):
        from datetime import timedelta
        return self.activo and timezone.now() - self.fecha_creacion <= timedelta(minutes=MINUTOS_PARA_EDITAR)

    @property
    def tiene_sticker(self):
        return bool(self.sticker_univoz or self.sticker_imagen)

    @property
    def sticker_url(self):
        if self.sticker_imagen:
            return self.sticker_imagen.url
        if self.sticker_univoz:
            from django.templatetags.static import static
            return static(f'stickers/{self.sticker_univoz}.webp')
        return ''

    @property
    def resumen(self):
        """El texto, o “Sticker” / “Foto” si respondió solo con eso (notificaciones, reportes)."""
        return self.contenido or ('Sticker' if self.tiene_sticker else 'Foto' if self.imagen else '')

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.hilo.ultima_actividad = self.fecha_creacion
        # CORRECCIÓN: Solo actualizamos la fecha, no reescribimos toda la fila
        self.hilo.save(update_fields=['ultima_actividad'])

class Notificacion(models.Model):
    TIPO_LIKE_HILO = 'like_hilo'
    TIPO_COMENTARIO = 'comentario'
    TIPO_LIKE_RESPUESTA = 'like_respuesta'
    TIPO_SEGUIDOR = 'seguidor'
    TIPO_LIKE_SUGERENCIA = 'like_sug'
    TIPO_COMENTARIO_SUGERENCIA = 'coment_sug'
    TIPO_MENCION = 'mencion'  # @usuario en un hilo, comentario, idea o respuesta (foro/menciones.py)
    TIPO_RETO = 'reto'        # un amigo te retó a un juego o te pide la revancha (juegos/servicio.py)
    
    TIPO_CHOICES = [
        (TIPO_LIKE_HILO, 'Like a hilo'),
        (TIPO_COMENTARIO, 'Comentario'),
        (TIPO_LIKE_RESPUESTA, 'Like a respuesta'),
        (TIPO_SEGUIDOR, 'Nuevo seguidor'),
        (TIPO_LIKE_SUGERENCIA, 'Like a sugerencia'),
        (TIPO_COMENTARIO_SUGERENCIA, 'Comentario en sugerencia'),
        (TIPO_MENCION, 'Mención'),
        (TIPO_RETO, 'Reto a un juego'),
    ]

    destinatario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='notificaciones', db_index=True
    )
    actores = models.ManyToManyField(
        settings.AUTH_USER_MODEL, related_name='notificaciones_generadas', blank=True
    )
    tipo = models.CharField(max_length=25, choices=TIPO_CHOICES)
    hilo = models.ForeignKey(Hilo, null=True, blank=True, on_delete=models.CASCADE)
    respuesta = models.ForeignKey(Respuesta, null=True, blank=True, on_delete=models.CASCADE)
    sugerencia = models.ForeignKey('Sugerencia', null=True, blank=True, on_delete=models.CASCADE)
    respuesta_sugerencia = models.ForeignKey('RespuestaSugerencia', null=True, blank=True, on_delete=models.CASCADE) 
    partida = models.ForeignKey('juegos.Partida', null=True, blank=True, on_delete=models.CASCADE)  # TIPO_RETO
    leido = models.BooleanField(default=False, db_index=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    ultima_actividad = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        ordering = ['-ultima_actividad']
        indexes = [models.Index(fields=['destinatario', 'leido'])]

    @property
    def primer_actor(self):
        """Primer actor usando el prefetch_related('actores') (actores.first() haría otra consulta)."""
        actores = list(self.actores.all())
        return actores[0] if actores else None

    def texto_nombres(self):
        todos_los_actores = list(self.actores.all())
        total_actores = len(todos_los_actores)
        primeros_actores = todos_los_actores[:2]
        nombres = ", ".join([actor.username for actor in primeros_actores])

        if total_actores > 2:
            return f"{nombres} y {total_actores - 2} más"
        return nombres

    GRUPOS = {
        TIPO_LIKE_HILO: 'megusta', TIPO_LIKE_RESPUESTA: 'megusta', TIPO_LIKE_SUGERENCIA: 'megusta',
        TIPO_COMENTARIO: 'respuestas', TIPO_COMENTARIO_SUGERENCIA: 'respuestas', TIPO_MENCION: 'respuestas',
        TIPO_SEGUIDOR: 'seguidores',
    }

    def url(self, actor=None):
        """
        A dónde lleva la notificación: al comentario concreto si lo hay (para responder ahí mismo),
        si no a la sugerencia, al hilo o al perfil de quien te siguió (si fueron varios, a tu lista de seguidores).
        """
        from django.urls import reverse
        if self.partida_id:
            return reverse('juegos_partida', args=[self.partida_id])
        if self.respuesta_id and self.respuesta.activo:
            return reverse('detalle_respuesta', kwargs={'public_id': self.respuesta.public_id})
        if self.respuesta_sugerencia_id:
            return reverse('detalle_respuesta_sugerencia', kwargs={'pk': self.respuesta_sugerencia_id})
        if self.sugerencia_id:
            return reverse('detalle_sugerencia', kwargs={'public_id': self.sugerencia.public_id})
        if self.hilo_id:
            return reverse('detalle_hilo', kwargs={'public_id': self.hilo.public_id})
        if self.tipo == self.TIPO_SEGUIDOR and len(self.actores.all()) > 1:
            # “ana, bob y 5 más empezaron a seguirte” → la lista de tus seguidores (no solo el primero)
            return reverse('seguidores', kwargs={'username': self.destinatario.username})
        actor = actor or self.primer_actor
        if actor is not None:
            return reverse('perfil_usuario', kwargs={'username': actor.username})
        return '#'

    @property
    def enlace(self):
        return self.url()

    @property
    def grupo(self):
        """Filtro del panel al que pertenece (Me gusta / Respuestas / Seguidores)."""
        return self.GRUPOS.get(self.tipo, 'otros')

    def texto_accion(self):
        total = len(self.actores.all())  # usa el prefetch_related('actores') si existe
        plural = total != 1
        textos = {
            self.TIPO_LIKE_HILO: 'les ha gustado tu hilo' if plural else 'le ha gustado tu hilo',
            self.TIPO_LIKE_RESPUESTA: 'les ha gustado tu comentario' if plural else 'le ha gustado tu comentario',
            self.TIPO_COMENTARIO: 'comentaron en tu hilo' if plural else 'comentó en tu hilo',
            self.TIPO_SEGUIDOR: 'empezaron a seguirte' if plural else 'empezó a seguirte',
            self.TIPO_LIKE_SUGERENCIA: 'apoyaron tu sugerencia' if plural else 'apoyó tu sugerencia',
            self.TIPO_COMENTARIO_SUGERENCIA: 'respondieron a tu sugerencia' if plural else 'respondió a tu sugerencia',
        }
        if self.tipo == self.TIPO_RETO:
            return 'quiere la revancha en 0 mata 0' if self.partida and self.partida.revancha_de_id else 'te retó a 0 mata 0'
        if self.tipo == self.TIPO_MENCION:
            donde = ('en una respuesta a una idea' if self.respuesta_sugerencia_id else 'en una idea' if self.sugerencia_id
                     else 'en un comentario' if self.respuesta_id else 'en un hilo')
            return ('te mencionaron ' if plural else 'te mencionó ') + donde
        return textos.get(self.tipo, '')

    def __str__(self):
        return f"Notificación para {self.destinatario} ({self.tipo})"

class SugerenciaQuerySet(models.QuerySet):
    def con_conteos(self, usuario=None):
        qs = self.select_related('usuario').annotate(
            conteo_likes=Count('likes', distinct=True),
            conteo_dislikes=Count('dislikes', distinct=True),
            conteo_respuestas=Count('respuestas', distinct=True),
        )
        if usuario is not None and usuario.is_authenticated:
            qs = qs.annotate(
                les_gusta_al_usuario=Exists(
                    Sugerencia.likes.through.objects.filter(sugerencia_id=OuterRef('pk'), usuarioforo_id=usuario.pk)
                ),
                no_les_gusta_al_usuario=Exists(
                    Sugerencia.dislikes.through.objects.filter(sugerencia_id=OuterRef('pk'), usuarioforo_id=usuario.pk)
                ),
            )
        # Con Count(...) Django ignora el Meta.ordering: sin esto el buzón salía desordenado (la nueva, abajo).
        return qs.order_by('-created_at', '-id')


class Sugerencia(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True, db_index=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    contenido = models.TextField(verbose_name="Contenido de la sugerencia")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    editada = models.BooleanField(default=False)  # su autor la cambió después de publicarla
    #likes para las sugerencias
    likes = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='sugerencias_likes', blank=True)
    dislikes = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='sugerencias_dislikes', blank=True)

    objects = SugerenciaQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Sugerencia de {self.usuario} - {self.created_at.strftime('%d/%m/%Y')}"    

class RespuestaSugerencia(models.Model):
    sugerencia = models.ForeignKey(Sugerencia, on_delete=models.CASCADE, related_name='respuestas')
    respuesta_padre = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='respuestas_hijas')
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    contenido = models.TextField()
    fecha_creacion = models.DateTimeField(auto_now_add=True, db_index=True)
    likes = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='respuestas_sugerencia_likes', blank=True)

    class Meta:
        ordering = ['fecha_creacion']

    def __str__(self):
        return f"Respuesta de {self.autor} en sugerencia {self.sugerencia.pk}"

class AvisoGlobal(models.Model):
    TIPOS = [
        ('info', 'Información (Azul)'),
        ('feature', 'Nueva Función (Morado)'),
        ('alert', 'Mantenimiento / Urgente (Rojo)'),
    ]

    titulo = models.CharField(max_length=150)
    mensaje = models.TextField(help_text="Texto corto del aviso")
    tipo = models.CharField(max_length=20, choices=TIPOS, default='info')
    activo = models.BooleanField(default=True, help_text="Desmárcalo para apagar el aviso a nivel global")
    fecha_creacion = models.DateTimeField(auto_now_add=True)       

    visto_por = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name='avisos_vistos')

    class Meta:
        ordering = ['-fecha_creacion'] 
        verbose_name = 'Aviso Global'
        verbose_name_plural = 'Avisos Globales'

    def __str__(self):
        return f"{self.titulo} ({self.get_tipo_display()})"    


class Reporte(models.Model):
    """
    Un reporte de un hilo, un comentario, un mensaje privado o un usuario.
    Se revisan todos juntos en el admin (Foro > Reportes). Se guarda una copia del texto
    reportado para que la prueba no desaparezca si el autor lo borra.
    """
    TIPO_HILO = 'hilo'
    TIPO_COMENTARIO = 'comentario'
    TIPO_MENSAJE = 'mensaje'
    TIPO_USUARIO = 'usuario'
    TIPOS = [
        (TIPO_HILO, 'Hilo'),
        (TIPO_COMENTARIO, 'Comentario'),
        (TIPO_MENSAJE, 'Mensaje privado'),
        (TIPO_USUARIO, 'Usuario'),
    ]

    MOTIVOS = [
        ('acoso', 'Acoso o bullying'),
        ('privado', 'Expone información o fotos de alguien'),
        ('odio', 'Odio o discriminación'),
        ('sexual', 'Contenido sexual'),
        ('violencia', 'Violencia o amenazas'),
        ('spam', 'Spam o estafa'),
        ('suplantacion', 'Cuenta falsa o suplantación'),
        ('otro', 'Otro motivo'),
    ]

    PENDIENTE = 'pendiente'
    RESUELTO = 'resuelto'
    DESCARTADO = 'descartado'
    ESTADOS = [(PENDIENTE, 'Pendiente'), (RESUELTO, 'Resuelto'), (DESCARTADO, 'Descartado')]

    # Qué se hizo al revisarlo (queda registrado junto a quién lo hizo).
    ACCIONES = [
        ('descartar', 'Descartado: no incumple las reglas'),
        ('resolver', 'Marcado como resuelto'),
        ('ocultar', 'Contenido ocultado'),
        ('suspender', 'Cuenta suspendida'),
    ]

    tipo = models.CharField(max_length=12, choices=TIPOS)
    motivo = models.CharField(max_length=15, choices=MOTIVOS, default='otro')
    detalle = models.CharField(max_length=3000, blank=True, default='')  # las denuncias desde el chat admiten texto largo
    # Vacío = reporte automático del filtro de imágenes (foro/filtro_imagenes.py).
    reportante = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name='reportes_enviados'
    )
    # Autor del contenido (o el propio usuario reportado): sirve para ver reincidentes.
    reportado = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='reportes_recibidos'
    )
    hilo = models.ForeignKey(Hilo, on_delete=models.SET_NULL, null=True, blank=True, related_name='reportes_detalle')
    respuesta = models.ForeignKey(Respuesta, on_delete=models.SET_NULL, null=True, blank=True, related_name='reportes')
    mensaje = models.ForeignKey('usuarios.Mensaje', on_delete=models.SET_NULL, null=True, blank=True, related_name='reportes')
    contenido_copia = models.TextField(blank=True, default='')
    estado = models.CharField(max_length=12, choices=ESTADOS, default=PENDIENTE, db_index=True)
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    revisado_en = models.DateTimeField(null=True, blank=True)
    revisado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='reportes_revisados'
    )
    accion = models.CharField(max_length=12, choices=ACCIONES, blank=True, default='')

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'Reporte'
        verbose_name_plural = 'Reportes'
        constraints = [
            # Cada persona reporta cada cosa una sola vez.
            models.UniqueConstraint(fields=['reportante', 'hilo'], condition=Q(tipo='hilo'), name='reporte_unico_hilo'),
            models.UniqueConstraint(fields=['reportante', 'respuesta'], condition=Q(tipo='comentario'), name='reporte_unico_comentario'),
            models.UniqueConstraint(fields=['reportante', 'mensaje'], condition=Q(tipo='mensaje'), name='reporte_unico_mensaje'),
            models.UniqueConstraint(fields=['reportante', 'reportado'], condition=Q(tipo='usuario'), name='reporte_unico_usuario'),
        ]

    def __str__(self):
        return f'{self.get_tipo_display()} de {self.reportado} ({self.get_motivo_display()})'


class PruebaReporte(models.Model):
    """
    Foto que adjunta quien denuncia a alguien desde el chat (capturas de acoso, amenazas...), o copia de
    una nota de voz de la persona denunciada (se copia al denunciar: así la prueba sigue aunque ella la
    borre). Va al bucket PRIVADO: solo la ve el equipo de moderación, con enlaces firmados que caducan.
    """
    reporte = models.ForeignKey(Reporte, on_delete=models.CASCADE, related_name='pruebas')
    imagen = models.ImageField(upload_to='pruebas_reportes/', storage=almacen_chat, blank=True, null=True)
    audio = models.FileField(upload_to='pruebas_reportes/', storage=almacen_chat, blank=True, null=True)
    # De qué mensaje es la copia de la nota de voz (para no copiarla dos veces si se vuelve a denunciar)
    mensaje_origen = models.PositiveIntegerField(null=True, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'Prueba del reporte {self.reporte_id}'


class ActividadDiaria(models.Model):
    """Un registro por persona y día en que entró a UniVoz (para activos diarios, semanales y retención)."""
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='actividad_diaria')
    fecha = models.DateField(db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['usuario', 'fecha'], name='actividad_unica_por_dia')]


class ContadorDiario(models.Model):
    """Contadores agregados por día (visitas de la portada, de dónde llegan, fotos bloqueadas...). Sin datos personales."""
    fecha = models.DateField()
    clave = models.CharField(max_length=60)
    valor = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['fecha', 'clave'], name='contador_unico_por_dia')]
        indexes = [models.Index(fields=['clave', 'fecha'])]


class LikesSemana(models.Model):
    """
    Likes que dio cada persona A OTRA en una semana (para la “Guerra de Campus”, foro/guerra.py). Los
    likes no guardan fecha, así que se cuentan aquí al darlos y se restan al quitarlos. Por parejas,
    para poner un tope a lo que dos cuentas pueden “alimentarse” entre ellas.
    """
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='likes_por_semana')
    destinatario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    semana = models.DateField(db_index=True)  # el lunes de esa semana
    likes = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['usuario', 'destinatario', 'semana'], name='likes_semana_unico')]
