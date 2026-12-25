"""The menu bar icon is Loro's head: a template image on macOS, a coloured one with a state dot elsewhere."""

import platform
import sys
import unittest
from unittest import mock

try:
    from loro_api import tray
except Exception as exc:  # pystray needs a screen: a headless Linux machine (like CI) has none
    raise unittest.SkipTest(f"the tray needs a display: {exc}") from exc


def _alpha_at(img, x: float, y: float) -> int:
    """Alpha of the pixel under the point (x, y) of the 24-unit drawing."""
    size = img.size[0]
    unit = size * 54 / 64 / 24
    offset = (size - 24 * unit) / 2
    return img.getpixel((int(offset + x * unit), int(offset + y * unit)))[3]


class MenuBarIconTests(unittest.TestCase):
    def test_on_macos_it_is_black_ink_on_transparency(self) -> None:
        with mock.patch.object(tray, "_MAC", True):
            img = tray._create_status_icon(True)

        self.assertEqual((64, 64), img.size)
        self.assertEqual("RGBA", img.mode)
        opaque = [rgba for rgba in img.getdata() if rgba[3] == 255]
        self.assertGreater(len(opaque), 400)
        self.assertTrue(all(rgba[:3] == (0, 0, 0) for rgba in img.getdata() if rgba[3]))
        self.assertEqual(0, img.getpixel((0, 0))[3])
        # The visor between the eyes is cut out, the head and the beak are ink.
        self.assertLess(_alpha_at(img, 12, 12.4), 16)
        for x, y in ((12, 9.5), (12, 17.5), (8.55, 14.6), (2.2, 15.8)):
            self.assertGreater(_alpha_at(img, x, y), 240, (x, y))

    def test_a_stopped_server_is_drawn_faded(self) -> None:
        with mock.patch.object(tray, "_MAC", True):
            running = tray._create_status_icon(True)
            stopped = tray._create_status_icon(False)

        self.assertEqual(255, max(running.getchannel("A").getdata()))
        self.assertEqual(110, max(stopped.getchannel("A").getdata()))
        solid = list(running.getchannel("A").getdata()).count(255)
        self.assertEqual(solid, list(stopped.getchannel("A").getdata()).count(110))

    def test_elsewhere_a_coloured_dot_tells_the_state(self) -> None:
        with mock.patch.object(tray, "_MAC", False):
            running = tray._create_status_icon(True)
            stopped = tray._create_status_icon(False)

        self.assertEqual((64, 64), running.size)
        self.assertEqual("RGBA", running.mode)
        self.assertEqual((34, 197, 94, 255), running.getpixel((53, 53)))
        self.assertEqual((239, 68, 68, 255), stopped.getpixel((53, 53)))
        self.assertEqual((138, 180, 248, 255), running.getpixel((32, 26)))

    def test_paths_are_flattened_into_closed_polygons(self) -> None:
        polygons = tray._path_polygons("M1 1H3V3L1 3ZM5 5C5 6 6 7 7 7Z", steps=4)

        self.assertEqual(2, len(polygons))
        self.assertEqual([(1, 1), (3, 1), (3, 3), (1, 3)], polygons[0])
        self.assertEqual((5, 5), polygons[1][0])
        self.assertEqual((7, 7), polygons[1][-1])
        self.assertEqual(5, len(polygons[1]))
        with self.assertRaises(ValueError):
            tray._path_polygons("M0 0A1 1 0 0 1 2 2Z")


@unittest.skipUnless(platform.system() == "Darwin", "AppKit only exists on macOS")
class RetinaMenuBarImageTests(unittest.TestCase):
    def _nsimage(self, img):
        import io

        import AppKit
        import Foundation

        png = io.BytesIO()
        img.save(png, "png")
        return AppKit.NSImage.alloc().initWithData_(Foundation.NSData(png.getvalue()))

    def test_the_template_has_two_pixels_per_point(self) -> None:
        import AppKit

        with mock.patch.object(tray, "_MAC", True):
            source = tray._create_status_icon(True)
        shown = self._nsimage(source.resize((22, 22)))

        sharp = tray._retina_template_image(source, shown)

        self.assertEqual((22.0, 22.0), (sharp.size().width, sharp.size().height))
        rep = sharp.representations()[0]
        self.assertIsInstance(rep, AppKit.NSBitmapImageRep)
        self.assertEqual((44, 44), (rep.pixelsWide(), rep.pixelsHigh()))

    def test_the_menu_bar_hook_swaps_in_the_sharp_template_once(self) -> None:
        with mock.patch.object(tray, "_MAC", True):
            source = tray._create_status_icon(True)
        button = mock.Mock()
        icon = mock.Mock(spec=["icon", "_assert_image", "_icon_image", "_status_item"])
        icon.icon = source
        icon._status_item.button.return_value = button

        def pystray_assert_image() -> None:
            if icon._icon_image is None:
                icon._icon_image = self._nsimage(source.resize((22, 22)))

        icon._icon_image = None
        icon._assert_image = pystray_assert_image
        tray.TrayController._follow_menu_bar_appearance(icon)

        icon._assert_image()
        icon._assert_image()

        self.assertTrue(icon._icon_image.isTemplate())
        self.assertEqual(44, icon._icon_image.representations()[0].pixelsWide())
        button.setImage_.assert_called_once_with(icon._icon_image)


if __name__ == "__main__":
    unittest.main()


class PinTrayIconTests(unittest.TestCase):
    def test_a_virtual_environment_is_pinned_by_the_interpreter_windows_records(self) -> None:
        venv = r"C:\Loro\venv\Scripts\pythonw.exe"
        base = r"C:\Python312\pythonw.exe"
        with mock.patch.object(sys, "executable", venv), mock.patch.object(sys, "_base_executable", base, create=True):
            found = tray._tray_executables()
        self.assertEqual({venv.lower(), base.lower(), r"c:\python312\python.exe", r"c:\loro\venv\scripts\python.exe"}, found)
        self.assertEqual({r"c:\x\app.exe"}, tray._tray_executables(r"C:\X\App.exe"))

    def test_does_nothing_outside_windows(self) -> None:
        if sys.platform == "win32":
            self.skipTest("this machine is Windows")
        self.assertFalse(tray.pin_tray_icon())


class TrayTitleAndFailureTests(unittest.TestCase):
    def test_the_title_is_latin_1_on_linux(self) -> None:
        """X11 window titles are Latin-1: a «—» crashed the tray, and the server with it, at start (found on Ubuntu)."""
        with mock.patch.object(platform, "system", return_value="Linux"):
            import importlib
            reloaded = importlib.reload(tray)
            try:
                f"Loro{reloaded._TITLE_DASH}Activo".encode("latin-1")
            finally:
                importlib.reload(tray)

    def test_a_tray_that_fails_leaves_the_server_running(self) -> None:
        controller = tray.TrayController.__new__(tray.TrayController)
        controller.icon = None
        controller._stop_event = mock.Mock()
        controller._start_server = mock.Mock()
        controller.cfg_mgr = mock.Mock()
        controller.cfg_mgr.config.onboarding_completed = True
        controller.cfg_mgr.config.port = 8791
        with mock.patch.object(tray.pystray, "Icon", side_effect=UnicodeEncodeError("latin-1", "—", 0, 1, "x")):
            controller.run()
        controller._stop_event.wait.assert_called_once()
