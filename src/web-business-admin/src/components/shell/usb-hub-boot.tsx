"use client";
import { useEffect } from "react";
import { bootUsbHub } from "@/lib/usbPrint/controller";

/** A device that is the USB print hub (Manage > Printers) prints again as soon as this app is open, on any screen: nothing to start. Renders nothing. */
export function UsbHubBoot() {
  useEffect(() => { bootUsbHub(); }, []);
  return null;
}
