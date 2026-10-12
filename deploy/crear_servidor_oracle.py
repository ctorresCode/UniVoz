"""
Intenta crear el servidor de UniVoz en Oracle Cloud (Always Free: Ampere A1, 2 OCPU, 12 GB, 200 GB)
probando los tres availability domains. Oracle suele responder "Out of host capacity" en Ashburn;
el workflow .github/workflows/crear-servidor.yml lo reintenta cada pocos minutos hasta conseguirlo.

Configuración por variables de entorno:
  OCI_USER, OCI_TENANCY, OCI_FINGERPRINT, OCI_REGION, OCI_KEY_FILE (o OCI_KEY con el contenido .pem)
  SSH_PUBLIC_KEY  clave pública que podrá entrar como "ubuntu"

Códigos de salida: 0 = el servidor existe o se acaba de crear · 2 = sin capacidad (reintentar) · 1 = error.
"""
import os
import sys
import tempfile
import time

import oci

NOMBRE = 'univoz'
SHAPE = 'VM.Standard.A1.Flex'
OCPUS, MEMORIA_GB, DISCO_GB = 2, 12, 200


def configuracion():
    key_file = os.environ.get('OCI_KEY_FILE')
    if not key_file:
        clave = os.environ.get('OCI_KEY', '').replace('\r', '').strip()
        if not clave:
            raise SystemExit('ERROR: falta el secreto OCI_KEY en GitHub (Settings > Secrets > Actions).')
        if 'BEGIN' not in clave or 'PRIVATE KEY' not in clave:
            raise SystemExit('ERROR: OCI_KEY no parece una clave .pem completa (debe incluir las líneas BEGIN/END PRIVATE KEY).')
        f = tempfile.NamedTemporaryFile('w', suffix='.pem', delete=False)
        f.write(clave + '\n')
        f.close()
        key_file = f.name
    config = {
        'user': os.environ['OCI_USER'],
        'fingerprint': os.environ['OCI_FINGERPRINT'],
        'tenancy': os.environ['OCI_TENANCY'],
        'region': os.environ.get('OCI_REGION', 'us-ashburn-1'),
        'key_file': key_file,
    }
    oci.config.validate_config(config)
    return config


def ya_existe(compute, compartimento):
    for i in compute.list_instances(compartimento, display_name=NOMBRE).data:
        if i.lifecycle_state in ('PROVISIONING', 'STARTING', 'RUNNING', 'STOPPING', 'STOPPED'):
            return i
    return None


def subred_publica(red, compartimento):
    for s in red.list_subnets(compartimento, lifecycle_state='AVAILABLE').data:
        if not s.prohibit_public_ip_on_vnic:
            return s
    raise SystemExit('No hay ninguna subred pública. Crea una red con "Set up a network with a wizard".')


def main():
    config = configuracion()
    c = config['tenancy']
    identidad = oci.identity.IdentityClient(config)
    compute = oci.core.ComputeClient(config)
    red = oci.core.VirtualNetworkClient(config)

    existente = ya_existe(compute, c)
    if existente:
        print(f'El servidor ya existe ({existente.lifecycle_state}). Nada que hacer.')
        return 0

    subred = subred_publica(red, c)
    imagen = compute.list_images(
        c, operating_system='Canonical Ubuntu', operating_system_version='24.04',
        shape=SHAPE, sort_by='TIMECREATED', sort_order='DESC',
    ).data[0]
    print(f'Imagen: {imagen.display_name} · subred: {subred.display_name}')

    ads = [a.name for a in identidad.list_availability_domains(c).data]
    # Primero el tamaño deseado; si no hay hueco, el pequeño (se libera más a menudo y luego se puede
    # ampliar a 2 OCPU / 12 GB desde la consola de Oracle sin reinstalar nada).
    for ocpus, memoria in ((OCPUS, MEMORIA_GB), (1, 6)):
        for ad in ads:
            detalles = oci.core.models.LaunchInstanceDetails(
                display_name=NOMBRE,
                compartment_id=c,
                availability_domain=ad,
                shape=SHAPE,
                shape_config=oci.core.models.LaunchInstanceShapeConfigDetails(ocpus=ocpus, memory_in_gbs=memoria),
                source_details=oci.core.models.InstanceSourceViaImageDetails(
                    image_id=imagen.id, boot_volume_size_in_gbs=DISCO_GB, boot_volume_vpus_per_gb=10,
                ),
                create_vnic_details=oci.core.models.CreateVnicDetails(subnet_id=subred.id, assign_public_ip=True),
                metadata={'ssh_authorized_keys': os.environ['SSH_PUBLIC_KEY'].strip()},
            )
            try:
                instancia = compute.launch_instance(detalles).data
            except oci.exceptions.ServiceError as e:
                if 'capacity' in (e.message or '').lower() or e.status in (429, 500):
                    print(f'{ad[-4:]} {ocpus} OCPU/{memoria} GB: sin capacidad ({e.status})')
                    time.sleep(2)
                    continue
                raise
            print(f'¡CREADO en {ad} con {ocpus} OCPU / {memoria} GB! id={instancia.id}')
            return 0

    print('Sin capacidad en ningún AD. Se reintentará.')
    return 2


if __name__ == '__main__':
    try:
        sys.exit(main())
    except oci.exceptions.ServiceError as e:
        if e.status == 401:
            sys.exit('ERROR 401: Oracle rechazó la API key. Revisa que OCI_KEY sea el .pem de la clave '
                     'con huella ' + os.environ.get('OCI_FINGERPRINT', '?'))
        sys.exit(f'ERROR de Oracle {e.status}: {e.code} - {e.message}')
