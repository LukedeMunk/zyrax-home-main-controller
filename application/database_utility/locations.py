################################################################################
#
#   File:   locations.py
#   Brief:  Database operations for device locations.
#
################################################################################
import configuration as c                                                       #Import application configuration variables
from server_manager import Location, app, db                                    #Import Flask application and database resources
from . import database_core as core                                             #Import database core helpers

LOCATION_ERRORS = {"unique constraint failed": c.TEXT_LOCATION_DUPLICATE}

################################################################################
#
#   @brief  Returns all locations in name order.
#
################################################################################
def get_locations():
    with app.app_context():
        return [core.row_to_dictionary(room) for room in Location.query.order_by(Location.name)]

################################################################################
#
#   @brief  Adds a location and returns its ID.
#   @param  config_dict         Location name and icon fields
#
################################################################################
def add_location(config_dict):
    with app.app_context():
        room = Location(**config_dict)
        db.session.add(room)
        success, message = core.commit_with_handling(LOCATION_ERRORS)
        return (True, room.id) if success else (False, message)

################################################################################
#
#   @brief  Updates the supplied location fields.
#   @param  location_id         Location ID
#   @param  config_dict         Location name and icon fields
#
################################################################################
def update_location(location_id, config_dict):
    with app.app_context():
        room = db.session.get(Location, location_id)
        if room is None:
            return False, c.TEXT_LOCATION_MISSING
        for field in ("name", "icon"):
            if field in config_dict:
                setattr(room, field, config_dict[field])
        return core.commit_with_handling(LOCATION_ERRORS)

################################################################################
#
#   @brief  Deletes a location and releases its device assignments.
#   @param  location_id         Location ID
#
################################################################################
def delete_location(location_id):
    with app.app_context():
        room = db.session.get(Location, location_id)
        if room is None:
            return False, c.TEXT_LOCATION_MISSING
        db.session.delete(room)
        return core.commit_with_handling()
