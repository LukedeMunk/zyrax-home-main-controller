/****************************************************************************/
/*
 * File:    configuration_page.js
 * Author:  Luke de Munk
 * Version: 0.10.0
 *
 * Brief:   Page controller for configuration.
 *
 *          More information:
 *          https://github.com/LukedeMunk/zyrax-home-main-controller
 */
/****************************************************************************/

import {
    API_URL_GET_OTA_PROGRESS, API_URL_RETRY_OTA, API_URL_RESET_CONFIGURATION
} from "../domain/endpoints.js";
import {
    TEXT_API_KEYS, TEXT_APPLICATION_CONFIGURATION_RESETTED_SUCCESSFULLY, TEXT_CANCEL,
    TEXT_DATE, TEXT_DELETE, TEXT_ERROR, TEXT_FATAL_ERROR, TEXT_FILES_INVALID,
    TEXT_FIRMWARE_FILENAME_INVALID, TEXT_FIRMWARE_FILE_NOT_SUPPORTED, TEXT_LOGS_FROM_MASTER,
    TEXT_MESSAGE, TEXT_NOTE, TEXT_NO_FILE_SELECTED, TEXT_NO_LOGS_FOUND,
    TEXT_Q_ARE_YOU_SURE, TEXT_Q_DELETE_APPLICATION_CONFIGURATION,
    TEXT_SUCCESS, TEXT_SYSTEM_UPDATING, TEXT_TIME,
    TEXT_TYPE, TEXT_OTA_COMPLETE, TEXT_OTA_RETRY, VAR_TEXT_OTA_SUMMARY, TEXT_OTA_INVALID,
    TEXT_UPLOADING_OTA_FILES, TEXT_UPLOAD_SUCCESSFULL, TEXT_FIRMWARE_UPDATES, TEXT_MASTER_VERSION,
    TEXT_LED_FIRMWARE, TEXT_INSTALL_FIRMWARE,
    TEXT_WARNING, TEXT_WELCOME, TEXT_WELCOME_TO_THE_CONFIGURATION_PAGE
} from "../domain/language_pack_english.js";
import { mountPage, readPageData } from "../core/page.js";
import { submitForm } from "../services/forms.js";
import { uploadOtaFile } from "../services/firmware.js";
import { mountModuleSettings } from "../ui_components/module_settings.js";
import { LoadingBannerManager, Overlay, StandardTable } from "../../vendor/templates/js/ui_components/index.js";

const { http, banners, popup, components, signal } = mountPage("configuration");
const settings = readPageData();
const { logs } = settings;
const logTypes = [TEXT_NOTE, TEXT_WARNING, TEXT_ERROR, TEXT_FATAL_ERROR];
const logTable = new StandardTable(document.getElementById("logTableContainer"), {
    title: TEXT_LOGS_FROM_MASTER,
    columns: [
        { key: "type", title: TEXT_TYPE, render: renderLogType },
        { key: "log", title: TEXT_MESSAGE, render: renderLogMessage },
        { key: "date", title: TEXT_DATE },
        { key: "time", title: TEXT_TIME }
    ],
    rows: logs,
    emptyMessage: TEXT_NO_LOGS_FOUND
}).mount();

const progress = new LoadingBannerManager(document.querySelector('[data-ref="firmware-progress"]')).mount();
const overlay = new Overlay(document.querySelector('[data-ref="firmware-overlay"]'), {
    fullPage: true
}).mount();
components.push(progress, overlay, logTable);
const version = document.getElementById("shellData").dataset.version;

//#region Elements
const otaPackageFileUploadElem = document.getElementById("otaPackageFileUpload");
const chooseFirmwareElem = document.getElementById("chooseFirmware");
const retryOtaElem = document.getElementById("retryOta");
const otaSummaryElem = document.getElementById("otaSummary");

document.getElementById("firmwareHeading").textContent = TEXT_FIRMWARE_UPDATES;
document.getElementById("currentVersionTitle").textContent = TEXT_MASTER_VERSION;
document.getElementById("ledFirmwareHeading").textContent = TEXT_LED_FIRMWARE;
document.getElementById("uploadOtaPackageBtnTitle").textContent = TEXT_INSTALL_FIRMWARE;
document.getElementById("currentMasterVersionField").textContent = version;
document.getElementById("modulesTitle").textContent = TEXT_API_KEYS;
retryOtaElem.textContent = TEXT_OTA_RETRY;

retryOtaElem.addEventListener("click", () => trackFirmware("retry"), { signal });
document.getElementById("resetToFactoryConfigurationBtn").addEventListener("click", resetSettings, { signal });
otaPackageFileUploadElem.addEventListener("change", uploadFirmware, { signal });

chooseFirmwareElem.addEventListener("click", () => otaPackageFileUploadElem.click(), { signal });
//#endregion Elements

mountModuleSettings(document, { http, signal, banners }, settings);

for (const [field, next] of [
    ["weatherApiKeyTxt", "telegramBotTokenTxt"], ["telegramBotTokenTxt", null]
]) {
    /****************************************************************************/
    /*!
     * @brief   Commits a field and advances focus when Enter is pressed.
     */
    /****************************************************************************/
    document.getElementById(field).addEventListener("keydown", event => {
        if (event.code === "Enter") {
            if (next) document.getElementById(next).focus();
            document.getElementById(field).dispatchEvent(new Event("change"));
        }
    }, { signal });
}


trackFirmware("resume");

if (new URLSearchParams(location.search).has("show_welcome_message")) {
    banners.show({
        title: TEXT_WELCOME,
        message: TEXT_WELCOME_TO_THE_CONFIGURATION_PAGE,
        type: "info"
    });
}

/****************************************************************************/
/*!
 * @brief   Confirms and resets the controller application configuration.
 */
/****************************************************************************/
async function resetSettings() {
    if (!(await popup.confirm({
        title: TEXT_Q_ARE_YOU_SURE,
        message: TEXT_Q_DELETE_APPLICATION_CONFIGURATION,
        type: "warning",
        confirmLabel: TEXT_DELETE,
        cancelLabel: TEXT_CANCEL
    }))) return;

    try {
        await submitForm(http, API_URL_RESET_CONFIGURATION, {}, signal);
        document.getElementById("weatherApiKeyTxt").value = "";
        document.getElementById("telegramBotTokenTxt").value = "";
        banners.show({
            title: TEXT_SUCCESS,
            message: TEXT_APPLICATION_CONFIGURATION_RESETTED_SUCCESSFULLY,
            type: "success"
        });
    } catch (error) {
        reportError(error);
    }
}

/****************************************************************************/
/*!
 * @brief   Displays a controller error unless the page has been disposed.
 * @param   error                   Failure to display.
 */
/****************************************************************************/
function reportError(error) {
    if (!signal.aborted) banners.show({ title: TEXT_ERROR, message: error.message, type: "error" });
}

/****************************************************************************/
/*!
 * @brief   Validates a firmware file and tracks the upload and installation.
 */
/****************************************************************************/
async function uploadFirmware() {
    const files = Array.from(otaPackageFileUploadElem.files);
    otaPackageFileUploadElem.value = "";

    if (files.length !== 1) {
        banners.show({
            title: TEXT_WARNING,
            message: files.length ? TEXT_FILES_INVALID : TEXT_NO_FILE_SELECTED,
            type: "warning"
        });

        return;
    }

    const file = files[0];
    const match = /^v(\d+)_(\d+)_(\d+)\.bin$/.exec(file.name);
    if (!match) {
        banners.show({
            title: TEXT_ERROR,
            message: file.name.endsWith(".bin")
                ? TEXT_FIRMWARE_FILENAME_INVALID
                : TEXT_FIRMWARE_FILE_NOT_SUPPORTED,
            type: "error"
        });

        return;
    }

    await trackFirmware("upload", file);
}

/****************************************************************************/
/*!
 * @brief   Displays the current batch, including failures after a page reload.
 * @param   state                   Current batch progress.
 * @returns Completion percentage.
 */
/****************************************************************************/
function displayProgress(state) {
    if (!Number.isInteger(state?.progress) || typeof state.finished !== "boolean"
        || !Array.isArray(state.failed_devices) || state.progress < 0 || state.progress > 100
        || ![state.total, state.successful, state.failed, state.active, state.waiting]
            .every(count => Number.isInteger(count) && count >= 0)
        || state.finished !== (state.active + state.waiting === 0)) {
        throw new Error(TEXT_OTA_INVALID);
    }

    otaSummaryElem.textContent = state.total ? VAR_TEXT_OTA_SUMMARY(state) : "";
    retryOtaElem.hidden = !state.finished || !state.failed;
    return state.progress;
}

/****************************************************************************/
/*!
 * @brief   Starts or resumes monitoring without resubmitting an uncertain POST.
 * @param   action                  Upload, retry or resume.
 * @param   file                    Selected package for uploads.
 */
/****************************************************************************/
async function trackFirmware(action, file) {
    if (otaPackageFileUploadElem.disabled) return;

    otaPackageFileUploadElem.disabled = true;
    chooseFirmwareElem.disabled = true;
    retryOtaElem.disabled = true;
    let task;

    try {
        if (action === "upload") {
            overlay.show();
            task = progress.show({ message: TEXT_UPLOADING_OTA_FILES, progress: 0 });

            await uploadOtaFile(file, signal, value => {
                progress.updateTask(task, { progress: value });
            });

            progress.close(task);
            task = undefined;
            overlay.hide();
            banners.show({ title: TEXT_SUCCESS, message: TEXT_UPLOAD_SUCCESSFULL, type: "success" });
        } else if (action === "retry") {
            const timeout = AbortSignal.any([signal, AbortSignal.timeout(15000)]);
            await submitForm(http, API_URL_RETRY_OTA, {}, timeout);
        } else {
            const state = await http.get(API_URL_GET_OTA_PROGRESS, {}, {
                signal: AbortSignal.any([signal, AbortSignal.timeout(15000)])
            });

            displayProgress(state);

            if (state.finished) return;
        }

        retryOtaElem.hidden = true;
        const state = await progress.poll(API_URL_GET_OTA_PROGRESS, {
            message: TEXT_SYSTEM_UPDATING,
            fetchImpl: (url, options) => fetch(url, {
                signal: AbortSignal.any([options.signal, signal, AbortSignal.timeout(15000)])
            }),
            progress: displayProgress,
            isFinished: result => result.finished
        }).promise;

        if (!signal.aborted) banners.show({
            title: TEXT_OTA_COMPLETE,
            message: otaSummaryElem.textContent,
            type: state.failed ? "warning" : "success"
        });
    } catch (error) {
        reportError(error);
    } finally {
        if (!signal.aborted) {
            if (task !== undefined) progress.close(task);
            overlay.hide();
            otaPackageFileUploadElem.disabled = false;
            chooseFirmwareElem.disabled = false;
            retryOtaElem.disabled = false;
        }
    }
}

/****************************************************************************/
/*!
 * @brief   Displays the localized severity with its log color.
 * @param   value                   Numeric controller log severity.
 */
/****************************************************************************/
function renderLogType(value) {
    const label = document.createElement("span");
    const severity = ["success", "warning", "error", "error"][value];

    if (severity) label.classList.add(severity);
    label.textContent = logTypes[value] ?? "";
    
    return label;
}

/****************************************************************************/
/*!
 * @brief   Highlights bracketed values without interpreting log messages as
            HTML.
 * @param   message                 Controller log text.
 */
/****************************************************************************/
function renderLogMessage(message) {
    const fragment = document.createDocumentFragment();
    for (const part of String(message).split(/(\[[^\]]*\])/)) {
        if (part.startsWith("[") && part.endsWith("]")) {
            const emphasis = document.createElement("strong");
            emphasis.textContent = part.slice(1, -1);
            fragment.append(emphasis);
        } else {
            fragment.append(part);
        }
    }

    return fragment;
}
