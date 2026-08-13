import AppKit
import CoreGraphics
import Foundation

guard let frontmostApplication = NSWorkspace.shared.frontmostApplication else {
    fputs("No se pudo determinar la aplicación en primer plano\n", stderr)
    exit(1)
}

let frontmostPID = frontmostApplication.processIdentifier
let windows = CGWindowListCopyWindowInfo(
    [.optionOnScreenOnly, .excludeDesktopElements],
    kCGNullWindowID
) as? [[String: Any]] ?? []

for window in windows {
    guard
        let ownerPID = window[kCGWindowOwnerPID as String] as? pid_t,
        ownerPID == frontmostPID,
        let layer = window[kCGWindowLayer as String] as? Int,
        layer == 0,
        let windowID = window[kCGWindowNumber as String] as? CGWindowID,
        let boundsDictionary = window[kCGWindowBounds as String] as? [String: Any],
        let bounds = CGRect(dictionaryRepresentation: boundsDictionary as CFDictionary),
        bounds.width > 0,
        bounds.height > 0
    else {
        continue
    }

    print(windowID)
    exit(0)
}

fputs("No se encontró una ventana visible para la aplicación en primer plano\n", stderr)
exit(1)
