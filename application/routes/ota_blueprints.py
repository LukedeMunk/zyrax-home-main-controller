################################################################################
#
# File:     ota_blueprints.py
# Version:  0.9.0
# Author:   Luke de Munk
# Brief:    Flask blueprints used for OTA features.
#
#           More information:
#           https://github.com/LukedeMunk/zyrax-home-main-controller
#
################################################################################
import os                                                                       #For filesystem and environment access
import re                                                                       #For validating structured input
from pathlib import Path                                                        #For filesystem paths
from shutil import copyfileobj                                                  #For buffered firmware copying
from tempfile import NamedTemporaryFile                                         #For staging firmware before atomic publication

from flask import Blueprint, request, send_file                                 #Import Flask for webhosting

import configuration as c                                                       #Import application configuration variables
from DeviceManager import DeviceManager                                         #Import device manager
from logger import loge                                                         #Import logging functions
from utilities.authentication import minimum_role_required                      #For endpoint access control
from utilities.response import generate_json_http_response                      #For building controller responses

# The LED build reports the generic Arduino project name arduino-lib-builder.
# Check product-specific API strings to catch accidentally swapped packages.
PRODUCT_MARKERS = {"ledstrip": b"/draw_leds\x00", "hub": b"/transmit_code\x00"}

dm = DeviceManager()
ota_bp = Blueprint("ota_blueprints", __name__)


################################################################################
#
#   @brief  Builds a product-specific path from a canonical version.
#   @param  device              Firmware product name
#   @param  version             Dotted firmware release
#   @return Path                Confined firmware path
#
################################################################################
def firmware_path(device, version):
    if device not in PRODUCT_MARKERS or not re.fullmatch(r"v[0-9]{1,3}(?:\.[0-9]{1,3}){2}", version):
        raise ValueError
    
    if any(int(part) > 255 or str(int(part)) != part for part in version[1:].split(".")):
        raise ValueError
    
    root = Path(c.OTA_FILE_DIRECTORY_PATH)
    folder = root / device
    path = folder / (version.replace(".", "_") + ".bin")

    if (folder.is_symlink() or path.is_symlink() or path.resolve().parent != root.resolve() / device):
        raise ValueError
    
    return path

################################################################################
#
#   @brief  Checks the application header, size and product marker.
#   @param  stream              Seekable binary image
#   @param  device              Firmware product name
#   @return int                 Image length in bytes
#
################################################################################
def validate_image(stream, device):
    size = stream.seek(0, os.SEEK_END)
    stream.seek(0)
    if device == "ledstrip" and size > c.OTA_LEDSTRIP_MAX_BYTES:
        raise OverflowError
    
    header = stream.read(36)

    if (len(header) != 36 or header[0] != 0xE9 or header[12:14] != b"\x09\x00"
            or header[32:] != b"\x32\x54\xcd\xab"):
        raise ValueError
    
    marker = PRODUCT_MARKERS[device]
    tail = b""
    while block := stream.read(65536):
        data = tail + block

        if marker in data:
            stream.seek(0)
            return size
        
        tail = data[-len(marker):]

    raise ValueError

################################################################################
#
#   @brief  Maps scheduling and file errors to HTTP responses.
#   @param  version             Dotted firmware release
#   @param  publish             Release preparation callback
#   @return Response            Scheduling result
#
################################################################################
def start_update(version, publish):
    try:
        status, message = dm.update_ledstrip_firmware(version, publish)
    except FileNotFoundError:
        status, message = c.HTTP_CODE_NOT_FOUND, c.TEXT_OTA_MISSING
    except OverflowError:
        status, message = 413, c.TEXT_OTA_OVERSIZED
    except ValueError:
        status, message = c.HTTP_CODE_BAD_REQUEST, c.TEXT_OTA_INVALID_IMAGE
    except OSError as error:
        loge(c.VAR_TEXT_OTA_STORAGE_FAILED.format(error))
        status, message = c.HTTP_CODE_INTERNAL_SERVER_ERROR, c.TEXT_OTA_STORAGE_ERROR
    return generate_json_http_response(status, message, True)


################################################################################
#
#   @brief  Accepts one LED release and schedules its installation.
#   @return Response            Upload result
#
################################################################################
@ota_bp.route(c.API_URL_UPLOAD_FIRMWARE_FILE, methods=["POST"])
@minimum_role_required()
def upload_ota_file():
    request.max_content_length = c.OTA_LEDSTRIP_MAX_BYTES + 65536
    files = request.files.getlist("otaFile")
    RE_OTA_FILE = r"v[0-9]{1,3}_[0-9]{1,3}_[0-9]{1,3}\.bin"

    if (len(files) != 1 or len(request.files) != 1 or request.form or not re.fullmatch(RE_OTA_FILE, files[0].filename or "")):
        return generate_json_http_response(c.HTTP_CODE_BAD_REQUEST, c.TEXT_OTA_INVALID_FILENAME, True)

    ############################################################################
    #
    #   @brief  Atomically publishes a validated application image.
    #   @param  version             Dotted firmware release
    #
    ############################################################################
    def publish(version):
        path = firmware_path("ledstrip", version)
        path.parent.mkdir(parents=True, exist_ok=True)

        validate_image(files[0].stream, "ledstrip")

        temporary = NamedTemporaryFile(dir=path.parent, delete=False)
        staging = Path(temporary.name)

        try:
            with temporary:
                copyfileobj(files[0].stream, temporary, length=65536)

            staging.replace(path)
        finally:
            staging.unlink(missing_ok=True)

    return start_update(files[0].filename[:-4].replace("_", "."), publish)


################################################################################
#
#   @brief  Retries only failed devices from the last batch.
#   @return Response            Scheduling result
#
################################################################################
@ota_bp.route(c.API_URL_RETRY_OTA, methods=["POST"])
@minimum_role_required()
def retry_ota():
    ############################################################################
    #
    #   @brief  Checks that the previous LED release is still available.
    #   @param  version             Dotted firmware release
    #
    ############################################################################
    def check_release(version):
        with firmware_path("ledstrip", version).open("rb") as stream:
            validate_image(stream, "ledstrip")

    return start_update(None, check_release)

################################################################################
#
#   @brief  Returns the current batch without caching.
#   @return tuple               Progress and response headers
#
################################################################################
@ota_bp.route(c.API_URL_GET_OTA_PROGRESS, methods=["GET"])
@minimum_role_required()
def get_ledstrip_ota_progress():
    return dm.get_ledstrip_ota_progress(), {"Cache-Control": "no-store"}

################################################################################
#
#   @brief  Streams a complete device application with its byte count.
#   @param  device              Firmware product name
#   @return Response            Binary image or error
#
################################################################################
@ota_bp.route(c.API_URL_DOWNLOAD_FIRMWARE_FILE, methods=["GET"])
def get_ota_file(device):
    versions = request.args.getlist("version")
    
    if len(versions) != 1 or len(request.args) != 1:
        return generate_json_http_response(c.HTTP_CODE_BAD_REQUEST, c.TEXT_OTA_EXPECTED_VERSION, True)
    
    try:
        path = firmware_path(device, versions[0])
        if not path.is_file():
            raise FileNotFoundError
        
        stream = path.open("rb")
        try:
            size = validate_image(stream, device)
            response = send_file(stream, mimetype="application/octet-stream", download_name=path.name,
                                 conditional=False, etag=False)
            response.content_length = size
            response.headers["Cache-Control"] = "no-store, no-transform"

            return response
        except Exception:
            stream.close()
            raise
        
    except FileNotFoundError:
        return generate_json_http_response(c.HTTP_CODE_NOT_FOUND, c.TEXT_OTA_MISSING, True)
    except OverflowError:
        return generate_json_http_response(413, c.TEXT_OTA_OVERSIZED, True)
    except ValueError:
        return generate_json_http_response(c.HTTP_CODE_BAD_REQUEST, c.TEXT_OTA_INVALID_REQUEST, True)
    except OSError as error:
        loge(c.VAR_TEXT_OTA_DOWNLOAD_FAILED.format(error))
        return generate_json_http_response(c.HTTP_CODE_INTERNAL_SERVER_ERROR, c.TEXT_OTA_STORAGE_ERROR, True)
