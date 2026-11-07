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
            'La PUCMM fue creada en 1962 por la Conferencia del Episcopado Dominicano y su nombre rinde homenaje a la encíclica «Mater et Magistra» del papa Juan XXIII. Nació en Santiago de los Caballeros y es una de las universidades privadas con más tradición del país. Además del campus de Santiago tiene un campus en Santo Domingo, de modo que estudiantes del Cibao y de la capital comparten la misma universidad.',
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
]

for _u in UNIVERSIDADES:  # «la UASD», pero «el INTEC» (Instituto)
    _u.setdefault('el', 'la')
    _u['del'] = 'del' if _u['el'] == 'el' else 'de la'
POR_SLUG = {u['slug']: u for u in UNIVERSIDADES}
GUIA_POR_SLUG = {g['slug']: g for g in GUIAS}
