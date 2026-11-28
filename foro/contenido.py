"""
Contenido público y propio de UniVoz: fichas de universidades y guías para estudiantes (foro/informacion.py).

Es lo que Google lee de UniVoz además de las páginas de información: texto original, útil para un universitario
dominicano y que no expone a nadie. Los datos de cada universidad son los públicos y conocidos (sitio oficial,
ciudad, tipo); lo que cambia cada cuatrimestre (precios, fechas de admisión) NO se pone: se manda a su web.
Para añadir una universidad o una guía basta con sumar una entrada aquí (y, la guía, su plantilla).
"""

UNIVERSIDADES = [
    {
        'slug': 'uasd', 'sigla': 'UASD', 'nombre': 'Universidad Autónoma de Santo Domingo', 'tipo': 'Pública',
        'sede': 'Ciudad Universitaria, Santo Domingo', 'fundada': '1538', 'web': 'https://uasd.edu.do',
        'resumen': 'La universidad pública del país y la primera de América. Si quieres estudiar casi cualquier carrera sin pagar una matrícula privada, aquí empieza todo.',
        'texto': [
            'La UASD es la universidad más grande de República Dominicana y la heredera de la primera universidad del continente americano. Es pública: la matrícula es muy baja comparada con las privadas, y por eso estudian en ella cientos de miles de dominicanos de todos los rincones del país.',
            'Además de la sede principal en la Ciudad Universitaria de Santo Domingo, tiene recintos y centros en muchas provincias, así que no hace falta mudarse a la capital para estudiar en ella. Su oferta cubre prácticamente todas las áreas: salud, derecho, ingenierías, ciencias, humanidades, artes, educación y agronomía.',
        ],
        'carreras': ['Medicina', 'Derecho', 'Contabilidad', 'Educación', 'Ingeniería Civil', 'Psicología', 'Enfermería', 'Informática'],
        'consejos': [
            'La selección de materias se llena rápido: ten tu lista y alternativas listas antes de que abra.',
            'Los grupos de WhatsApp de cada carrera y de cada sección son la mejor fuente de avisos de cambios de aula y de profesor.',
            'Aprovecha las bibliotecas y laboratorios del campus: son gratis para ti y suelen estar menos llenos temprano.',
        ],
    },
    {
        'slug': 'pucmm', 'sigla': 'PUCMM', 'nombre': 'Pontificia Universidad Católica Madre y Maestra', 'tipo': 'Privada (católica)',
        'sede': 'Santiago de los Caballeros, con campus en Santo Domingo', 'fundada': '1962', 'web': 'https://pucmm.edu.do',
        'resumen': 'Una de las universidades privadas más grandes y conocidas del país, con su campus principal en Santiago y otro en la capital.',
        'texto': [
            'La PUCMM fue creada en 1962 por la Conferencia del Episcopado Dominicano y su nombre rinde homenaje a la encíclica “Mater et Magistra” del papa Juan XXIII. Nació en Santiago de los Caballeros y es una de las universidades privadas con más tradición del país. Además del campus de Santiago tiene un campus en Santo Domingo, de modo que estudiantes del Cibao y de la capital comparten la misma universidad.',
            'Es conocida por sus programas de medicina, derecho, ingenierías y arquitectura, y por su vida de campus: clubes, deportes, voluntariado y actividades culturales. Muchos estudiantes llegan desde otras provincias y viven cerca del campus de Santiago.',
        ],
        'carreras': ['Medicina', 'Derecho', 'Ingeniería Telemática', 'Ingeniería Mecatrónica', 'Ingeniería Industrial', 'Arquitectura', 'Comunicación Social', 'Administración de Empresas'],
        'consejos': [
            'Si vienes de otra provincia, busca residencia o compañeros de piso desde antes de empezar: cerca del campus se llena.',
            'Únete a algún club o grupo estudiantil el primer año; es la forma más fácil de hacer amigos de otras carreras.',
            'Revisa el sistema de becas por índice académico: mantener buenas notas puede bajarte mucho el costo.',
        ],
    },
    {
        'slug': 'intec', 'sigla': 'INTEC', 'el': 'el', 'nombre': 'Instituto Tecnológico de Santo Domingo', 'tipo': 'Privada',
        'sede': 'Santo Domingo', 'fundada': '1972', 'web': 'https://www.intec.edu.do',
        'resumen': 'La referencia en ingenierías y tecnología de la capital, con un calendario por trimestres que va a otro ritmo.',
        'texto': [
            'INTEC abrió sus puertas en 1972 y es una universidad privada de Santo Domingo muy conocida por sus ingenierías, sus carreras de tecnología y sus programas de negocios y ciencias de la salud. Su calendario académico se organiza en trimestres (febrero-abril, mayo-julio, agosto-octubre y noviembre-enero), así que el ritmo es más intenso que en las universidades por cuatrimestre o semestre.',
            'Sus estudiantes suelen trabajar en proyectos prácticos, competencias de programación, emprendimiento e investigación. Muchas empresas de tecnología del país buscan pasantes entre sus estudiantes.',
        ],
        'carreras': ['Ingeniería de Software', 'Ingeniería de Sistemas', 'Ingeniería Industrial', 'Ingeniería Civil', 'Ingeniería Mecatrónica', 'Ingeniería Biomédica', 'Medicina', 'Economía'],
        'consejos': [
            'Con trimestres, una semana floja se nota enseguida: organiza tus entregas desde el primer día.',
            'Participa en hackatones y competencias: son la mejor carta de presentación para tu primera pasantía en tecnología.',
            'Arma grupo de estudio para las materias de ciencias básicas (cálculo, física): es donde más gente se atrasa.',
        ],
    },
    {
        'slug': 'unibe', 'sigla': 'UNIBE', 'nombre': 'Universidad Iberoamericana', 'tipo': 'Privada',
        'sede': 'Santo Domingo', 'fundada': '1982', 'web': 'https://www.unibe.edu.do',
        'resumen': 'Universidad privada de la capital muy conocida por medicina, odontología, psicología y diseño.',
        'texto': [
            'UNIBE es una universidad privada sin fines de lucro fundada en 1982, con su campus principal en Gazcue, en el centro de Santo Domingo. Es especialmente conocida por sus carreras de ciencias de la salud, como medicina y odontología, que atraen también a estudiantes de otros países.',
            'También tiene una oferta fuerte en psicología, arquitectura, diseño, derecho y negocios. Los grupos suelen ser más pequeños que en las universidades grandes, lo que facilita el trato con los profesores.',
        ],
        'carreras': ['Medicina', 'Odontología', 'Psicología', 'Arquitectura', 'Diseño', 'Derecho', 'Administración de Empresas', 'Nutrición'],
        'consejos': [
            'En las carreras de salud, los laboratorios y las prácticas pesan mucho: no te atrases con los informes.',
            'Como el campus está en plena ciudad, planifica tu transporte y el parqueo en horas pico.',
            'Aprovecha que los grupos son pequeños para preguntar y conocer a tus profesores: luego te recomiendan.',
        ],
    },
    {
        'slug': 'unphu', 'sigla': 'UNPHU', 'nombre': 'Universidad Nacional Pedro Henríquez Ureña', 'tipo': 'Privada',
        'sede': 'Santo Domingo', 'fundada': '1966', 'web': 'https://unphu.edu.do',
        'resumen': 'Universidad privada con un campus amplio y verde en la capital, con mucha tradición en arquitectura, salud y agronomía.',
        'texto': [
            'La UNPHU fue fundada en abril de 1966 por un grupo de profesores y lleva el nombre de Pedro Henríquez Ureña, uno de los grandes intelectuales dominicanos. Es una universidad privada sin fines de lucro de Santo Domingo con un campus amplio, con mucha zona verde, algo poco común en la capital.',
            'Tiene tradición en arquitectura, odontología, medicina, derecho e ingenierías, y es de las pocas universidades de la capital con carreras de agronomía y veterinaria.',
        ],
        'carreras': ['Arquitectura', 'Odontología', 'Medicina', 'Derecho', 'Ingeniería Civil', 'Agronomía', 'Medicina Veterinaria', 'Psicología'],
        'consejos': [
            'Si estudias arquitectura o diseño, ve organizando un portafolio con tus mejores proyectos desde el primer año.',
            'El campus es grande: aprende pronto dónde quedan tus aulas y laboratorios para no llegar tarde.',
            'Las ferias y exposiciones de las escuelas son buenas para conocer gente de otras carreras.',
        ],
    },
    {
        'slug': 'unapec', 'sigla': 'UNAPEC', 'nombre': 'Universidad APEC', 'tipo': 'Privada',
        'sede': 'Santo Domingo', 'fundada': '1965', 'web': 'https://unapec.edu.do',
        'resumen': 'Universidad privada de la capital fuerte en negocios, tecnología e idiomas, con horarios pensados para quien estudia y trabaja.',
        'texto': [
            'UNAPEC nació en 1965 como el Instituto de Estudios Superiores, creado por Acción Pro Educación y Cultura (APEC), y en 1983 pasó a llamarse Universidad APEC. Es una universidad privada de Santo Domingo conocida por sus carreras de negocios, mercadeo, contabilidad, tecnología e idiomas. Su escuela de idiomas es muy popular también entre quienes no estudian una carrera allí.',
            'Muchos de sus estudiantes trabajan mientras estudian, así que tiene secciones en distintos horarios, incluidos los de la noche. Su ubicación en el centro de la ciudad hace que sea fácil llegar en transporte público.',
        ],
        'carreras': ['Administración de Empresas', 'Mercadeo', 'Contabilidad', 'Ingeniería de Software', 'Publicidad', 'Turismo', 'Idiomas', 'Ingeniería Financiera'],
        'consejos': [
            'Si trabajas, arma tu horario combinando secciones de la mañana y la noche: hay más opciones de las que parece.',
            'Aprovecha los cursos de idiomas: el inglés abre muchas puertas en las pasantías.',
            'Los proyectos de mercadeo y publicidad son ideales para tu portafolio: guárdalos todos.',
        ],
    },
    {
        'slug': 'oym', 'sigla': 'O&M', 'nombre': 'Universidad Organización y Método', 'tipo': 'Privada',
        'sede': 'Santo Domingo, con recintos en varias provincias', 'fundada': '1966', 'web': 'https://www.udoym.edu.do',
        'resumen': 'Universidad privada con recintos en muchas provincias y una matrícula accesible, pensada para estudiar cerca de casa.',
        'texto': [
            'La O&M fue fundada en enero de 1966 y es una de las universidades privadas con más estudiantes del país. Su gran ventaja es la presencia en muchas provincias: además de su sede en Santo Domingo tiene recintos en ciudades como Santiago, Puerto Plata, Moca, La Romana y San José de Ocoa, de modo que muchos estudiantes no tienen que mudarse para ir a la universidad.',
            'Su oferta incluye contabilidad, administración, derecho, informática, ingenierías y educación, con horarios para quienes trabajan. Es una opción muy común para quienes buscan un costo más accesible que el de otras privadas.',
        ],
        'carreras': ['Contabilidad', 'Administración de Empresas', 'Derecho', 'Informática', 'Ingeniería Industrial', 'Educación', 'Mercadeo', 'Psicología'],
        'consejos': [
            'Pregunta en tu recinto qué materias se ofrecen cada período: no todos los recintos tienen las mismas secciones.',
            'Si trabajas, prioriza las materias más pesadas en los períodos en que tienes menos carga en el trabajo.',
            'Mantén copia de tus récords de notas: te sirven para becas y para pasantías.',
        ],
    },
    {
        'slug': 'utesa', 'sigla': 'UTESA', 'nombre': 'Universidad Tecnológica de Santiago', 'tipo': 'Privada',
        'sede': 'Santiago de los Caballeros, con recintos en varias ciudades', 'fundada': '1974', 'web': 'https://www.utesa.edu',
        'resumen': 'Universidad privada nacida en Santiago, con recintos en varias ciudades y muy conocida en el Cibao.',
        'texto': [
            'UTESA es una universidad privada fundada en Santiago de los Caballeros en 1974 y hoy es la universidad privada con más estudiantes de República Dominicana. Además de Santiago tiene recintos en Santo Domingo y en ciudades como Puerto Plata, Moca, Mao y Dajabón, así que es una de las opciones más comunes para estudiar en el Cibao.',
            'Ofrece carreras de salud, como medicina y odontología, además de ingenierías, informática, derecho y negocios, y recibe también estudiantes de otros países.',
        ],
        'carreras': ['Medicina', 'Odontología', 'Ingeniería en Sistemas', 'Ingeniería Civil', 'Derecho', 'Contabilidad', 'Administración de Empresas', 'Arquitectura'],
        'consejos': [
            'Si estudias en Santiago y vienes de un pueblo cercano, organiza bien tus horarios de guagua para no perder la primera hora.',
            'Busca compañeros de tu misma carrera en otros recintos: comparten apuntes y experiencias de los mismos profesores.',
            'Las carreras de salud piden mucha práctica: empieza a buscar dónde hacer tus pasantías con tiempo.',
        ],
    },
    {
        'slug': 'isfodosu', 'sigla': 'ISFODOSU', 'el': 'el', 'nombre': 'Instituto Superior de Formación Docente Salomé Ureña',
        'tipo': 'Pública (formación de maestros)', 'sede': 'Santo Domingo, con recintos en varias provincias',
        'fundada': '2003 (raíces en 1880)', 'web': 'https://isfodosu.edu.do',
        'resumen': 'La institución pública que forma a los maestros del país, heredera de las escuelas normales de Hostos y Salomé Ureña.',
        'texto': [
            'El ISFODOSU continúa la tradición de la Escuela Normal fundada por Eugenio María de Hostos en 1880 y del Instituto de Señoritas que dirigió Salomé Ureña. Con su nombre actual existe desde 2003 y depende del Ministerio de Educación (MINERD), con autonomía académica y administrativa.',
            'Su misión es formar a los docentes de la escuela dominicana. Tiene recintos en Santo Domingo, Santiago, San Juan de la Maguana, San Pedro de Macorís y Licey al Medio, y muchos de sus estudiantes entran con becas del programa Formación Docente de Excelencia.',
        ],
        'carreras': ['Educación Inicial', 'Educación Primaria', 'Matemática', 'Lengua Española y Literatura', 'Ciencias Sociales', 'Ciencias Naturales', 'Educación Física', 'Inglés'],
        'consejos': [
            'Si entras con beca, revisa bien sus condiciones: suele pedir mantener un índice mínimo cada período.',
            'Las prácticas en escuelas empiezan pronto: aprovéchalas para aprender de maestros con experiencia.',
            'Si el recinto te queda lejos, organízate con compañeros de tu zona para el transporte.',
        ],
    },
    {
        'slug': 'ucsd', 'sigla': 'UCSD', 'nombre': 'Universidad Católica Santo Domingo', 'tipo': 'Privada (católica)',
        'sede': 'Santo Domingo', 'fundada': '1982', 'web': 'https://www.ucsd.edu.do',
        'resumen': 'Universidad católica de la capital, dirigida por la Fundación Universitaria Católica bajo el Arzobispado de Santo Domingo.',
        'texto': [
            'La UCSD abrió en 1982 y obtuvo su personalidad jurídica en 1984. Es una universidad privada católica: su máximo órgano es la Fundación Universitaria Católica y el arzobispo de Santo Domingo es su gran canciller.',
            'Ofrece carreras en áreas como derecho, negocios, salud, ingeniería, humanidades y educación, en un ambiente de tamaño medio donde es fácil conocer a compañeros y profesores.',
        ],
        'carreras': ['Derecho', 'Administración de Empresas', 'Contabilidad', 'Psicología', 'Educación', 'Ingeniería Industrial', 'Informática', 'Enfermería'],
        'consejos': [
            'Pregunta por los programas de ayuda económica de la universidad antes de inscribirte.',
            'Participa en las actividades de pastoral y voluntariado si te interesan: hay mucha vida estudiantil ahí.',
            'Ten en cuenta el tráfico de la capital al elegir tus secciones.',
        ],
    },
    {
        'slug': 'uapa', 'sigla': 'UAPA', 'nombre': 'Universidad Abierta para Adultos', 'tipo': 'Privada (a distancia)',
        'sede': 'Santiago de los Caballeros, con recintos en Santo Domingo y Nagua', 'fundada': '1991', 'web': 'https://www.uapa.edu.do',
        'resumen': 'Pionera de la educación a distancia en el país: pensada para quienes trabajan y quieren estudiar a su ritmo.',
        'texto': [
            'La UAPA nació en Santiago en 1991 con una idea distinta: una universidad para adultos que trabajan, con un modelo a distancia y semipresencial. Es considerada la pionera de la educación superior a distancia en República Dominicana.',
            'Además de su sede en Santiago tiene recintos en Santo Domingo y Nagua, y ha graduado a decenas de miles de profesionales. También ha llevado sus programas a centros correccionales del país.',
        ],
        'carreras': ['Educación', 'Psicología', 'Derecho', 'Contabilidad', 'Administración de Empresas', 'Informática', 'Mercadeo', 'Trabajo Social'],
        'consejos': [
            'Estudiar a distancia exige disciplina: fija días y horas fijas a la semana para tus asignaciones.',
            'Aprovecha los encuentros presenciales con tu facilitador para aclarar dudas: valen oro.',
            'Forma un grupo de WhatsApp con tus compañeros de asignatura para no quedarte solo.',
        ],
    },
    {
        'slug': 'unicaribe', 'sigla': 'UNICARIBE', 'nombre': 'Universidad del Caribe', 'tipo': 'Privada (a distancia y semipresencial)',
        'sede': 'Santo Domingo', 'fundada': '1995', 'web': 'https://unicaribe.edu.do',
        'resumen': 'Universidad de la capital con un modelo semipresencial y virtual, para estudiar sin dejar el trabajo.',
        'texto': [
            'UNICARIBE empezó a funcionar en 1995 y fue reconocida ese mismo año por decreto. Se define como una universidad a distancia e inclusiva, con un modelo semipresencial que usa mucho la tecnología.',
            'Sus programas virtuales y semipresenciales permiten acomodar los estudios al horario de cada uno, por eso la eligen muchas personas que trabajan o tienen familia.',
        ],
        'carreras': ['Educación', 'Contabilidad', 'Administración de Empresas', 'Mercadeo', 'Derecho', 'Informática', 'Psicología', 'Turismo'],
        'consejos': [
            'En las materias virtuales, revisa la plataforma a diario: las fechas de entrega se pasan rápido.',
            'Ten un buen lugar y una buena conexión para tus clases y evaluaciones en línea.',
            'Si trabajas, planifica cuántas materias puedes llevar de verdad cada período.',
        ],
    },
    {
        'slug': 'uce', 'sigla': 'UCE', 'nombre': 'Universidad Central del Este', 'tipo': 'Privada',
        'sede': 'San Pedro de Macorís', 'fundada': '1970', 'web': 'https://www.uce.edu.do',
        'resumen': 'La primera universidad privada del Este, en San Pedro de Macorís, muy conocida por su escuela de medicina.',
        'texto': [
            'La UCE fue fundada en octubre de 1970 en San Pedro de Macorís por iniciativa del Dr. José A. Hazim Azar, con el apoyo de empresarios de la provincia. Fue la primera universidad privada de la región Este del país.',
            'Es especialmente conocida por su escuela de medicina, que recibe también a estudiantes de otros países, y de ella han egresado decenas de miles de profesionales.',
        ],
        'carreras': ['Medicina', 'Odontología', 'Derecho', 'Arquitectura', 'Ingeniería Civil', 'Contabilidad', 'Administración de Empresas', 'Turismo'],
        'consejos': [
            'Si vienes de otra ciudad, busca alojamiento cerca de la universidad desde antes de empezar.',
            'En medicina, organiza tu estudio desde el primer período: las materias básicas son la base de todo.',
            'Haz amigos estudiantes de otros países: practicas idiomas y amplías tus contactos.',
        ],
    },
    {
        'slug': 'unev', 'sigla': 'UNEV', 'nombre': 'Universidad Nacional Evangélica', 'tipo': 'Privada (evangélica)',
        'sede': 'Santo Domingo, con recinto en Santiago', 'fundada': '1986', 'web': 'https://unev.edu.do',
        'resumen': 'Universidad privada de inspiración evangélica, con recintos en Santo Domingo y Santiago.',
        'texto': [
            'La UNEV fue fundada en 1986 y está vinculada a la Fundación Evangélica Universitaria. Está reconocida por el Ministerio de Educación Superior, Ciencia y Tecnología y tiene recintos en Santo Domingo y en Santiago de los Caballeros.',
            'Ofrece carreras de grado y posgrado en educación, negocios, salud, tecnología y teología, y en los últimos años ha abierto un centro de investigación y tecnología en Gazcue.',
        ],
        'carreras': ['Educación', 'Psicología', 'Contabilidad', 'Administración de Empresas', 'Derecho', 'Informática', 'Enfermería', 'Teología'],
        'consejos': [
            'Pregunta por los horarios de fin de semana si trabajas entre semana.',
            'Aprovecha los grupos pequeños para participar y conocer a tus profesores.',
            'Si estudias en Santiago, consulta qué carreras se ofrecen en ese recinto.',
        ],
    },
]

GUIAS = [
    {
        'slug': 'como-conseguir-pasantia', 'titulo': 'Cómo conseguir tu primera pasantía en República Dominicana',
        'resumen': 'Dónde buscar, cómo prepararte y qué decir en la entrevista para conseguir tu primera pasantía siendo estudiante.',
        'minutos': 7, 'icono': 'edificio', 'color': 'bg-azul-claro',
    },
    {
        'slug': 'becas-universitarias', 'titulo': 'Becas para universitarios en República Dominicana',
        'resumen': 'Los tipos de becas y ayudas que existen para estudiar en RD y fuera, y cómo aumentar tus posibilidades de ganar una.',
        'minutos': 6, 'icono': 'trofeo', 'color': 'bg-sol-claro',
    },
    {
        'slug': 'cv-sin-experiencia', 'titulo': 'Cómo hacer tu CV si todavía no tienes experiencia',
        'resumen': 'Qué poner en tu currículum cuando aún estás estudiando, con un ejemplo y los errores que más se repiten.',
        'minutos': 6, 'icono': 'nota', 'color': 'bg-menta-claro',
    },
    {
        'slug': 'prepararse-para-los-finales', 'titulo': 'Cómo prepararte para los finales sin morir en el intento',
        'resumen': 'Un plan de estudio para las últimas semanas del cuatrimestre: organización, técnicas que funcionan y cómo cuidarte.',
        'minutos': 5, 'icono': 'reloj', 'color': 'bg-coral-claro',
    },
    {
        'slug': 'como-elegir-carrera', 'titulo': 'Cómo elegir carrera sin equivocarte (tanto)',
        'resumen': 'Preguntas que te ayudan a decidir qué estudiar, cómo investigar una carrera y qué hacer si ya empezaste y dudas.',
        'minutos': 6, 'icono': 'brujula', 'color': 'bg-lila-claro',
    },
    {
        'slug': 'indice-academico', 'titulo': 'Cómo funciona el índice académico y cómo subirlo',
        'resumen': 'Qué es el índice, cómo se calcula con los créditos, por qué importa y qué hacer para mejorarlo.',
        'minutos': 5, 'icono': 'trofeo', 'color': 'bg-sol-claro',
    },
    {
        'slug': 'inscribirse-en-la-uasd', 'titulo': 'Cómo inscribirte en la UASD paso a paso',
        'resumen': 'Los documentos que necesitas, la solicitud en línea, la prueba de admisión y qué hacer después.',
        'minutos': 5, 'icono': 'edificio', 'color': 'bg-azul-claro',
    },
    {
        'slug': 'becas-para-estudiar-fuera', 'titulo': 'Becas para estudiar fuera del país',
        'resumen': 'Cómo prepararte para estudiar en el extranjero con beca: idioma, documentos, carta de motivación y dónde buscar.',
        'minutos': 6, 'icono': 'mundo', 'color': 'bg-menta-claro',
    },
    {
        'slug': 'como-preparar-una-exposicion', 'titulo': 'Cómo preparar una exposición que no dé sueño',
        'resumen': 'Estructura, diapositivas, ensayo y nervios: todo para exponer bien en clase, solo o en grupo.',
        'minutos': 5, 'icono': 'mensaje', 'color': 'bg-coral-claro',
    },
    {
        'slug': 'cuanto-cuesta-estudiar', 'titulo': 'Cuánto cuesta estudiar en la universidad en RD: los gastos que debes calcular',
        'resumen': 'Matrícula, créditos, libros, transporte y más: cómo calcular el costo real de tu carrera y ahorrar.',
        'minutos': 6, 'icono': 'llave', 'color': 'bg-azul-claro',
    },
]

for _u in UNIVERSIDADES:  # “la UASD”, pero “el INTEC” (Instituto)
    _u.setdefault('el', 'la')
    _u['del'] = 'del' if _u['el'] == 'el' else 'de la'
POR_SLUG = {u['slug']: u for u in UNIVERSIDADES}
GUIA_POR_SLUG = {g['slug']: g for g in GUIAS}
