################################################################################
#
# File:     configuration_blueprints.py
# Version:  0.9.0
# Author:   Luke de Munk
# Brief:    Flask blueprints used for application configuration features.
#
#           More information:
#           https://github.com/LukedeMunk/zyrax-home-main-controller
#
################################################################################
from flask import Blueprint, request, after_this_request, session               #Import flask blueprints and requests
import configuration as c                                                       #Import application configuration variables
from logger import logi, logw, loge                                             #Import logging functions

import json                                                                     #For JSON handling
import os                                                                       #For file handling
from WeatherServiceClient import WeatherServiceClient                           #Import the weather service client
from TelegramServiceClient import TelegramServiceClient                         #Import the Telegram service client
from threading import Timer                                                     #For thread synchronization and scheduling
import keyring                                                                  #For operating system credential storage

from utilities.authentication import minimum_role_required                      #For endpoint access control
from utilities.response import generate_json_http_response                      #For building controller responses

configuration_bp = Blueprint("configuration_blueprints", __name__)

weather_client = WeatherServiceClient()
telegram_client = TelegramServiceClient()

################################################################################
#
#   @brief  Updates the application configuration.
#
################################################################################
@configuration_bp.route(c.API_URL_UPDATE_WEATHER_CONFIGURATION, methods=["POST"])
@minimum_role_required()
def update_weather_configuration():
    weather_location_changed = False

    if "weather_service_enabled" in request.form:
        c.dynamic_config.weather_service_enabled = int(request.form.get("weather_service_enabled"))

    if "weather_api_key" in request.form:
        c.dynamic_config.weather_api_key = request.form.get("weather_api_key")
        result = weather_client.reload_api_key()
        if not result[0]:
            return generate_json_http_response(c.HTTP_CODE_BAD_REQUEST, result[1])

    if "weather_location" in request.form:
        c.dynamic_config.weather_location = request.form.get("weather_location")
        weather_location_changed = True

    if weather_location_changed:
        result = weather_client.set_location()
        if result[0]:
            c.dynamic_config.weather_location = result[1]["detail"]
            logi(c.VAR_TEXT_WEATHER_UPDATED.format(c.dynamic_config.weather_location))
        else:
            logi(c.VAR_TEXT_WEATHER_FAILED.format(result[1]))
            return generate_json_http_response(c.HTTP_CODE_BAD_REQUEST, result[1])
    

    return generate_json_http_response(c.HTTP_CODE_OK, {"weather_location" : c.dynamic_config.weather_location})


################################################################################
#
#   @brief  Updates provided Telegram settings while preserving omitted values.
#   @return Response           Current Telegram service state
#
################################################################################
@configuration_bp.route(c.API_URL_UPDATE_TELEGRAM_CONFIGURATION, methods=["POST"])
@minimum_role_required()
def update_telegram_configuration():
    if "telegram_service_enabled" in request.form:
        c.dynamic_config.telegram_service_enabled = int(request.form.get("telegram_service_enabled"))
    if "telegram_bot_token" in request.form:
        c.dynamic_config.telegram_bot_token = request.form.get("telegram_bot_token")

    if not telegram_client.reload_configuration()[0]:
        loge(c.TEXT_TELEGRAM_TOKEN_UNAVAILABLE)
    
    return generate_json_http_response(c.HTTP_CODE_OK, {"telegram_state" : telegram_client.get_service_state()})


################################################################################
#
#   @brief  Updates the application configuration.
#
################################################################################
@configuration_bp.route(c.API_URL_REBOOT_APPLICATION, methods=["POST"])
@minimum_role_required()
def reboot_application():
    #TODO to be implemented
    return generate_json_http_response(c.HTTP_CODE_OK)

################################################################################
#
#   @brief  Resets the application configuration file.
#
################################################################################
@configuration_bp.route(c.API_URL_RESET_CONFIGURATION, methods=["POST"])
@minimum_role_required()
def reset_configuration():
    c.dynamic_config.reset()
        
    @after_this_request
    def shutdown(response):
        Timer(0.1, lambda: os._exit(0)).start()
        return response
    
    return generate_json_http_response(c.HTTP_CODE_OK)
