################################################################################
#
# File:     Ledstrip.py
# Version:  0.9.0
# Author:   Luke de Munk
# Class:    Ledstrip
# Brief:    For handling ledstrip functionality and storing states.
#
#           More information:
#           https://github.com/LukedeMunk/zyrax-home-main-controller
#
################################################################################
import configuration as c                                                       #Import application configuration variables
import requests                                                                 #Import requests for sending commands over HTTP
from logger import logi, logw, loge                                             #Import logging functions
from threading import Event                                                     #For waking the OTA worker on a device report
from time import monotonic                                                      #For elapsed time independent of clock changes
import socket                                                                   #Import socket for checking connection
import database_utility as db_util                                              #Import utility for database functionality
import json                                                                     #To generate JSON response strings

class Ledstrip:
    ################################################################################
    #
    #   @brief  Loads LED state and the saved API version.
    #   @param  init_dict               Saved device and LED-strip configuration
    #
    ################################################################################
    def __init__(self, init_dict):
        self.id = init_dict["id"]
        self.name = init_dict["name"]
        self.hostname = init_dict["hostname"]
        self.ip_address = init_dict["ip_address"]
        self.port = init_dict["port"]
        self.firmware_version = init_dict["firmware_version"]
        self.ota_state = c.OTA_STATE_IDLE
        self.ota_target_version = None
        self.ota_start_time = None
        self.ota_boot_reported = False
        self.ota_failure_reported = False
        self._ota_signal = None
        self.api_version = init_dict.get("api_version", c.DEFAULT_LEDSTRIP_API_VERSION)
        self.power = init_dict["power"]
        self.brightness = init_dict["brightness"]
        self.mode = init_dict["mode"]
        self.power_animation = init_dict["power_animation"]
        self.reported_power = None
        self.reported_brightness = None
        self.reported_mode = None
        self.model_id = init_dict["model_id"]
        self.has_sensor = init_dict["has_sensor"]
        self.sensor_inverted = init_dict["sensor_inverted"]
        self.sensor_model = init_dict["sensor_model"]
        self.sensor_state = init_dict["sensor_state"]
        
        self.power_setted_by_sensor = False
        self.connection_status = False

    ################################################################################
    #
    #   @brief  Sends the specified command with the specified parameters.
    #   @param  command                 Command to send (HTTP url)
    #   @param  parameters_dict         Dictionary of parameters
    #   @return tuple                   (False, [reason]) on error and (True,
    #                                   [response]) on success
    #
    ################################################################################
    def send_command(self, command, parameters_dict={}):
        parameter_string = ""
        
        for parameter in parameters_dict:
            parameter_string += parameter + "="                                     #Parameter name
            parameter_string += str(parameters_dict[parameter]) + "&"               #Parameter value

        parameter_string = parameter_string[0:-1]
        url = "http://" + self.hostname + ".home/api/" + self.api_version + "/" + command
        if parameter_string:
            url += "?" + parameter_string

        try:
            response = requests.get(url, timeout=10)
            self.check_connection_status(True)
        except:
            self.check_connection_status(False)
            logw(c.VAR_TEXT_CANNOT_BE_SEND.format(url, self.name))
            return (False, "")

        logi(c.VAR_TEXT_SEND_TO.format(url, self.name))

        if response.status_code != c.HTTP_CODE_OK:
            return (False, response.text)
        
        response = response.text
        if response == "":
            return (True, response)
        
        try:
            response = json.loads(response)
        except:
            loge(c.VAR_TEXT_JSON_ERROR.format(response))
            
        return (True, response)

    ################################################################################
    #
    #   @brief  Sends the specified POST command with the specified parameters.
    #   @param  command                 Command to send (HTTP url)
    #   @param  parameters_dict         Dictionary of parameters
    #   @return tuple                   (False, [reason]) on error and (True,
    #                                   [response]) on success
    #
    ################################################################################
    def send_post_command(self, command, parameters_dict={}):
        url = "http://" + self.hostname + ".home/api/" + self.api_version + "/" + command
        
        try:
            response = requests.post(url=url, data=parameters_dict, timeout=10)
            self.check_connection_status(True)
        except:
            self.check_connection_status(False)
            logw(c.VAR_TEXT_CANNOT_BE_SEND.format(url, self.name))

            return (False, c.TEXT_DEVICE_DISCONNECTED)

        logi(c.VAR_TEXT_SEND_TO.format(url, self.name))

        if response.status_code != c.HTTP_CODE_OK:
            return (False, response.text)
        
        response = response.text
        if response == "":
            return (True, response)
        
        try:
            response = json.loads(response)
        except:
            loge(c.VAR_TEXT_JSON_ERROR.format(response))
        
        return (True, response)

    ################################################################################
    #
    #   @brief  Updates the configuration of the ledstrip.
    #   @param  config_dict             Configuration dictionary
    #   @return tuple                   (False, [reason]) on error and (True,
    #                                   [response]) on success
    #
    ################################################################################
    def configure(self, config_dict):
        db_util.update_device(self.id, config_dict)

        config_dict.pop("name", None)
        config_dict.pop("ip", None)

        if len(config_dict.values()) == 0:
            return (True, "")

        config_dict["id"] = self.id

        result = self.send_post_command(c.LED_COMMAND_SET_CONFIGURATION, config_dict)

        if result[0]:
            logi(c.VAR_TEXT_UPDATED_DEVICE.format(self.name))
            if "hostname" in config_dict:
                self.hostname = config_dict["hostname"]
        else:
            logi(c.VAR_TEXT_CANNOT_UPDATE_LEDSTRIP.format(self.name, result[1]))

        return result
        
    ################################################################################
    #
    #   @brief  Refreshes reported state without changing desired settings.
    #   @return bool                    True if successful
    #
    ################################################################################
    def download_states(self):
        result = self.send_command(c.LED_COMMAND_GET_STATES)
        
        if not result[0]:
            loge(c.TEXT_CANNOT_GET_STATES)
            return False
        
        self.reported_power = int(result[1]["power"])
        self.reported_brightness = int(result[1]["brightness"])
        self.reported_mode = int(result[1]["mode"])

        return True
        
    ################################################################################
    #
    #   @brief  Downloads the mode configurations from the ledstrip.
    #   @return tuple               (False, [reason]) on error and (True,
    #                               [response]) on success
    #
    ################################################################################
    def download_mode_configurations(self):
        result = self.send_command(c.LED_COMMAND_GET_MODE_CONFIGURATIONS)

        if not result[0]:
            loge(c.TEXT_CANNOT_GET_MODE_CONFIGURATIONS)

        return result
    
    ################################################################################
    #
    #   @brief  Downloads configuration and stores the reported API version.
    #   @return tuple               (False, [reason]) on error and (True,
    #                               [response]) on success
    #
    ################################################################################
    def download_configuration(self):
        result = self.send_command(c.LED_COMMAND_GET_CONFIGURATION)

        if not result[0]:
            loge(c.TEXT_CANNOT_GET_MODE_CONFIGURATIONS)
            return result

        if not isinstance(result[1], dict):
            return (False, c.TEXT_LED_CONFIGURATION_INVALID)

        api_version = result[1].get("api_version", self.api_version)
        if api_version != self.api_version:
            db_util.update_device(self.id, {"api_version": api_version})
            self.api_version = api_version

        return result

    ################################################################################
    #
    #   @brief  TO BE IMPLEMENTED
    #   @return bool                    True if successful
    #
    ################################################################################
    #def download_sensor_triggers(self):
    #    result = self.send_command(c.LED_COMMAND_GET_CONFIGURATION)
    #    
    #    if not result[0]:
    #        loge("Cannot get sensor triggers")
    #        return False
    
    #    return True
    
    ################################################################################
    #
    #   @brief  Sets the ID of the ledstrip.
    #   @param  id                      Device ID
    #   @return bool                    True if successful
    #
    ################################################################################
    def set_id(self, id):
        self.id = id
        result = self.send_post_command(c.LED_COMMAND_SET_CONFIGURATION, {"id" : id})
        
        return result[0]
    
    ################################################################################
    #
    #   @brief  Updates the LED addressing of the ledstrip.
    #   @param  address_dict            Dictionary list of the addresses, None to
    #                                   only send the addressing to the ledstrip
    #   @return bool                    True if successful
    #
    ################################################################################
    def update_led_addressing(self, address_dict=None):
        if address_dict is not None:
            db_util.update_device(self.id, address_dict)
            
        db_ledstrip = db_util.get_ledstrip(self.id, True)
        leds = []

        for led in db_ledstrip["leds"]:
            leds.append(led["address"])

        return self.send_post_command(c.LED_COMMAND_SET_CONFIGURATION, {"led_addresses" : "[" + ", ".join(str(address) for address in leds) + "]", "number_of_leds": len(leds)})

    ################################################################################
    #
    #   @brief  Updates the connection status of the ledstrip.
    #   @param  status              Status to set, None to check the status
    #
    ################################################################################
    def check_connection_status(self, status=None):
        if status is not None:
            if self.connection_status == status:
                return
            
            self.connection_status = status
            db_util.update_device(self.id, {"connection_status" : self.connection_status})
            return
        
        status = False

        logi(self.hostname)
        try:
            ip = socket.gethostbyname(self.hostname)
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            socket.setdefaulttimeout(1)
            if s.connect_ex((ip, self.port)) == 0:
                status = True

            s.close()
        except:
            loge(c.TEXT_LED_LOOKUP_FAILED)
        
        if self.connection_status == status:
            return
        
        self.connection_status = status
        db_util.update_device(self.id, {"connection_status" : self.connection_status})
    
    ################################################################################
    #
    #   @brief  Reboots the controller.
    #   @return bool                True if successful
    #
    ################################################################################
    def reboot(self):
        result = self.send_post_command(c.LED_COMMAND_REBOOT)
        return result[0]

    ############################################################################
    #
    #   @brief  Queues the requested release without changing the installed
    #           version.
    #   @param  version             Dotted firmware version
    #
    ############################################################################
    def queue_ota(self, version):
        self.ota_target_version = version
        self.ota_start_time = None
        self.ota_boot_reported = False
        self.ota_failure_reported = False
        self._ota_signal = Event()
        self.ota_state = c.OTA_STATE_WAITING

    ############################################################################
    #
    #   @brief  Checks whether this LED strip still belongs to an active update.
    #   @return bool                True while queued, downloading or verifying
    #
    ############################################################################
    def is_ota_busy(self):
        return self.ota_state in (c.OTA_STATE_WAITING, c.OTA_STATE_DOWNLOADING_FIRMWARE,
                                  c.OTA_STATE_INSTALLING_FIRMWARE)

    ############################################################################
    #
    #   @brief  Applies a callback under the device manager's batch lock.
    #   @param  state               Validated OTA state
    #   @return int                 HTTP acknowledgement
    #
    ############################################################################
    def set_ota_state(self, state):
        if self.ota_failure_reported:
            return c.HTTP_CODE_OK if state == c.OTA_STATE_FAILED else c.HTTP_CODE_CONFLICT
        
        if self.ota_boot_reported and self.is_ota_busy():
            return c.HTTP_CODE_OK if state == c.OTA_STATE_FINISHED else c.HTTP_CODE_CONFLICT
        
        if state == self.ota_state:
            return c.HTTP_CODE_OK
        
        if not self.is_ota_busy() or self.ota_state == c.OTA_STATE_WAITING:
            return c.HTTP_CODE_CONFLICT

        if state == c.OTA_STATE_FINISHED:
            self.ota_boot_reported = True
            self.ota_state = c.OTA_STATE_INSTALLING_FIRMWARE
            self._ota_signal.set()
        elif state == c.OTA_STATE_FAILED:
            self.ota_failure_reported = True
            self._ota_signal.set()
        elif state == c.OTA_STATE_INSTALLING_FIRMWARE:
            self.ota_state = state
        else:
            return c.HTTP_CODE_CONFLICT

        return c.HTTP_CODE_OK

    ############################################################################
    #
    #   @brief  Stores a verified release before changing the local version.
    #   @param  version             Reported firmware version
    #   @return bool                Whether the database commit succeeded
    #
    ############################################################################
    def save_firmware_version(self, version):
        success, _ = db_util.update_device(self.id, {"firmware_version": version})
        if success:
            self.firmware_version = version

        return success

    ############################################################################
    #
    #   @brief  Dispatches a queued release and resolves uncertain POST responses.
    #   @return bool                Whether the selected release is running
    #
    ############################################################################
    def install_queued_firmware(self):
        if not 1 <= self.id < 255:
            return False

        version = self.ota_target_version.replace(".", "_")
        accepted, message = self.update_ledstrip_firmware(version)
        
        # A dropped response can leave the controller running the update.
        if not accepted and message != c.TEXT_DEVICE_DISCONNECTED:
            return False

        return self._verify_ota()

    ############################################################################
    #
    #   @brief  Checks the running release after boot or a missed callback.
    #   @return bool                Whether the target is running
    #
    ############################################################################
    def _verify_ota(self):
        deadline = self.ota_start_time + c.OTA_TIMEOUT_SECONDS
        while not self.ota_failure_reported:
            remaining = max(0, deadline - monotonic())
            self._ota_signal.wait(min(c.OTA_VERIFY_INTERVAL_SECONDS, remaining))
            self._ota_signal.clear()
            if self.ota_failure_reported:
                return False

            success, config = self.download_configuration()
            if (success and isinstance(config, dict) and type(config.get("id")) is int
                    and config["id"] == self.id
                    and config.get("firmware_version") == self.ota_target_version):
                return True
            if monotonic() >= deadline:
                return False

        return False

    ################################################################################
    #
    #   @brief  Sends the OTA firmware update command to the ledstrip.
    #   @param  version                 Version to update to
    #   @return tuple                   Acceptance and response or connection error
    #
    ################################################################################
    def update_ledstrip_firmware(self, version):
        return self.send_post_command(c.LED_COMMAND_UPDATE_FIRMWARE, {"version": version})

    ################################################################################
    #
    #   @brief  Updates the power.
    #   @param  power                   On(1)/Off(0)
    #   @param  by_sensor_automation    Whether a sensor automation set power
    #   @return bool                    True if successful
    #
    ################################################################################
    def set_power(self, power, by_sensor_automation=False):
        self.power = power
        self.power_setted_by_sensor = by_sensor_automation
        result = self.send_post_command(c.LED_COMMAND_SET_POWER, {"power" : power})
        return result[0]

    ################################################################################
    #
    #   @brief  Updates the brightness.
    #   @param  brightness              Brightness to set (0-255)
    #   @return bool                    True if successful
    #
    ################################################################################
    def set_brightness(self, brightness):            
        self.brightness = int(brightness)
        result = self.send_post_command(c.LED_COMMAND_SET_BRIGHTNESS, {"brightness" : self.brightness})
        return result[0]

    ################################################################################
    #
    #   @brief  Updates the mode.
    #   @param  mode                    Mode to set
    #   @return bool                    True if successful
    #
    ################################################################################
    def set_mode(self, mode):
        self.mode = int(mode)
        result = self.send_post_command(c.LED_COMMAND_SET_MODE, {"mode" : self.mode})
        return result[0]

    ################################################################################
    #
    #   @brief  Updates the model.
    #   @param  model_id                Model ID to set
    #   @return bool                    True if successful
    #
    ################################################################################
    def set_model(self, model_id):
        self.model_id = int(model_id)
        result = self.send_post_command(c.LED_COMMAND_SET_CONFIGURATION, {"model_id" : self.model_id})
        return result[0]

    ################################################################################
    #
    #   @brief  Updates the (real-time) ledstrip coloring.
    #   @param  leds                    List of HEX color strings for the
    #                                   corresponding LEDs
    #   @return bool                    True if successful
    #
    ################################################################################
    def realtime_ledstrip_coloring(self, leds):
        result = self.send_post_command(c.LED_COMMAND_DRAW_LEDS, {"leds" : "['" + "', '".join(str(color)[1:] for color in leds) + "']"})
        return result[0]

    ################################################################################
    #
    #   @brief  Sends mode configuration parameters to the ledstrip.
    #   @param  mode_id                 Mode ID
    #   @param  start_mode              If True, the mode is started in the ledstrip
    #   @return bool                    True if successful
    #
    ################################################################################
    def send_mode_configuration(self, mode_id, start_mode=True):
        mode_config = db_util.get_ledstrip_mode_configuration(mode_id, self.id)
        parameters = {}

        color_parameter_ids = {
            c.PARAMETER_ID_COLOR1,
            c.PARAMETER_ID_COLOR2,
        }

        for parameter in mode_config["parameters"]:
            parameter_id = parameter["mode_parameter_id"]
            value1 = parameter["value1"]
            value2 = parameter["value2"]

            if parameter_id in color_parameter_ids:
                color = str(value1).removeprefix("#")

                if isinstance(value2, str):
                    use_gradient = value2.casefold() == "true"
                else:
                    use_gradient = bool(value2)

                parameters[str(parameter_id)] = json.dumps(
                    [color, int(use_gradient)],
                    separators=(",", ":"),
                )

            elif parameter_id == c.PARAMETER_ID_COLOR_RANGE:
                parameters[str(parameter_id)] = json.dumps(
                    [value1, value2],
                    separators=(",", ":"),
                )

            else:
                #
                if value1 == "False" or value1 == "True":
                    value1 = value1.casefold() == "true"

                if isinstance(value1, bool):
                        value1 = int(value1)

                parameters[str(parameter_id)] = value1

        parameters["mode"] = int(mode_id)

        if start_mode:
            if not db_util.update_device(self.id, {"mode": mode_id})[0]:
                return False
            self.mode = int(mode_id)
            parameters["start_mode"] = 1

        result = self.send_post_command(c.LED_COMMAND_CONFIG_MODE, parameters)
        return result[0]
        
    ################################################################################
    #
    #   @brief  Updates the power animation.
    #   @param  power_animation         Power animation to set
    #   @return bool                    True if successful
    #
    ################################################################################
    def set_power_animation(self, power_animation):
        if power_animation >= c.NUM_POWER_ANIMATIONS:
            return False

        self.power_animation = power_animation

        result = self.send_post_command(c.LED_COMMAND_SET_CONFIGURATION, {"power_animation" : power_animation})
        return result[0]
        
    ################################################################################
    #
    #   @brief  Updates the (possible) sensor of the ledstrip.
    #   @param  has_sensor              True if sensor is connected
    #   @param  sensor_inverted         True if sensor is inverted
    #   @param  sensor_model            Model of the sensor
    #   @return bool                    True if successful
    #
    ################################################################################
    def update_sensor(self, has_sensor=None, sensor_inverted=None, sensor_model=None):
        config_dict = {}
        if has_sensor is not None:
            self.has_sensor = has_sensor
            config_dict["has_sensor"] = has_sensor
        if sensor_inverted is not None:
            self.sensor_inverted = sensor_inverted
            config_dict["sensor_inverted"] = sensor_inverted
        if sensor_model is not None:
            self.sensor_model = sensor_model
            config_dict["sensor_model"] = sensor_model

        if config_dict == {}:
            return True

        result = self.send_post_command(c.LED_COMMAND_SET_CONFIGURATION, config_dict)
        return result[0]
