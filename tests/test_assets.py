"""Comprehensive unit & real-archive tests for the OpenEcliptic graphics & audio pipeline."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from openecliptic.assets import (
    convert_assets,
    detect_audio_tools,
    expand_3x4_to_rmxp_4x4,
    infer_animation_grid,
    is_ogg_vorbis,
    is_pcm_wav,
    load_and_key_image,
    repack_12frame_row_to_rmxp_4x4,
)
from openecliptic.ir import (
    EngineFamily,
    EngineProfile,
    EngineVariant,
    SpriteLayout,
    TransparencyMode,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
ARCHIVES_DIR = REPO_ROOT / "archives"


class TestGraphicsCoreUnit(unittest.TestCase):
    """Pixel-accurate synthetic tests for color-keying, sprite repacking, and animation grids."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="openecliptic_test_unit_")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_color_key_modes_bmp_and_png(self) -> None:
        # 1. BMP with lime-green (#26EF0B) background at (0,0) and red foreground at (1,0)
        bmp_lime = self.tmp / "konfuze.bmp"
        im = Image.new("RGB", (4, 4), (0x26, 0xEF, 0x0B))
        im.putpixel((1, 0), (200, 10, 10))
        im.save(bmp_lime, format="BMP")

        rgba = load_and_key_image(bmp_lime, TransparencyMode.AUTO_TOP_LEFT)
        self.assertEqual(rgba.mode, "RGBA")
        self.assertEqual(rgba.getpixel((0, 0))[3], 0)
        self.assertEqual(rgba.getpixel((1, 0)), (200, 10, 10, 255))

        # 2. BMP with hardcoded BLACK even when (0,0) is dark charcoal #181818 (PW Items.bmp trap)
        bmp_pw = self.tmp / "pw_items.bmp"
        im2 = Image.new("RGB", (4, 4), (0, 0, 0))
        im2.putpixel((0, 0), (24, 24, 24))
        im2.putpixel((2, 2), (255, 200, 50))
        im2.save(bmp_pw, format="BMP")

        rgba_black = load_and_key_image(bmp_pw, TransparencyMode.BLACK)
        self.assertEqual(rgba_black.getpixel((0, 0)), (24, 24, 24, 255))
        self.assertEqual(rgba_black.getpixel((1, 1))[3], 0)
        self.assertEqual(rgba_black.getpixel((2, 2)), (255, 200, 50, 255))

        # 3. Crystalshire DE DX8 BMP with hardcoded MAGENTA (#FF00FF), even if (0,0) is not magenta
        bmp_cs = self.tmp / "csde.bmp"
        im3 = Image.new("RGB", (4, 4), (255, 0, 255))
        im3.putpixel((0, 0), (10, 20, 30))
        im3.save(bmp_cs, format="BMP")

        rgba_mag = load_and_key_image(bmp_cs, TransparencyMode.MAGENTA)
        self.assertEqual(rgba_mag.getpixel((0, 0)), (10, 20, 30, 255))
        self.assertEqual(rgba_mag.getpixel((3, 3))[3], 0)

        # 4. Explicit RGB hex string
        rgba_exp = load_and_key_image(
            bmp_lime, TransparencyMode.EXPLICIT_RGB, explicit_rgb="#C80A0A"
        )
        self.assertEqual(rgba_exp.getpixel((1, 0))[3], 0)
        self.assertEqual(rgba_exp.getpixel((0, 0))[3], 255)

        # 5. Native PNG alpha & Indexed+tRNS preservation
        png_rgba = self.tmp / "native.png"
        im4 = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
        im4.putpixel((2, 1), (0, 0, 0, 255))  # opaque black must NOT be keyed away on PNG
        im4.save(png_rgba, format="PNG")
        loaded_png = load_and_key_image(png_rgba, TransparencyMode.AUTO_TOP_LEFT)
        self.assertEqual(loaded_png.getpixel((0, 0))[3], 0)
        self.assertEqual(loaded_png.getpixel((2, 1)), (0, 0, 0, 255))

    def test_12frame_mega_strip_to_rmxp_4x4_direction_and_frame_order(self) -> None:
        """Verify U,D,L,R x 3 horizontal strip maps to RMXP rows D,L,R,U and [stand,w1,stand,w2]."""
        fw, fh = 8, 8
        strip = Image.new("RGBA", (fw * 12, fh), (0, 0, 0, 0))
        # Assign 12 distinct colors: legacy dirs 0=Up, 1=Down, 2=Left, 3=Right
        colors = [
            (10, 0, 0, 255), (20, 0, 0, 255), (30, 0, 0, 255),     # Up:    0,1,2
            (0, 10, 0, 255), (0, 20, 0, 255), (0, 30, 0, 255),     # Down:  3,4,5
            (0, 0, 10, 255), (0, 0, 20, 255), (0, 0, 30, 255),     # Left:  6,7,8
            (10, 10, 0, 255), (20, 20, 0, 255), (30, 30, 0, 255),  # Right: 9,10,11
        ]
        for idx, col in enumerate(colors):
            block = Image.new("RGBA", (fw, fh), col)
            strip.paste(block, (idx * fw, 0))

        rmxp = repack_12frame_row_to_rmxp_4x4(strip, fw, fh)
        self.assertEqual(rmxp.size, (fw * 4, fh * 4))

        expected_rows = [
            # Row 0 = Down:  [D0, D1, D0, D2]
            [colors[3], colors[4], colors[3], colors[5]],
            # Row 1 = Left:  [L0, L1, L0, L2]
            [colors[6], colors[7], colors[6], colors[8]],
            # Row 2 = Right: [R0, R1, R0, R2]
            [colors[9], colors[10], colors[9], colors[11]],
            # Row 3 = Up:    [U0, U1, U0, U2]
            [colors[0], colors[1], colors[0], colors[2]],
        ]
        for r in range(4):
            for c in range(4):
                px = rmxp.getpixel((c * fw + 2, r * fh + 2))
                self.assertEqual(px, expected_rows[r][c], f"Mismatch at row={r}, col={c}")

    def test_3x4_rmvx_to_rmxp_4x4_expansion(self) -> None:
        """Verify 3-column [walkL, stand, walkR] expands to 4-column [stand, walkL, stand, walkR]."""
        fw, fh = 8, 8
        sheet = Image.new("RGBA", (fw * 3, fh * 4), (0, 0, 0, 0))
        for r in range(4):
            for c in range(3):
                color = (r * 50 + 10, c * 80 + 20, 100, 255)
                sheet.paste(Image.new("RGBA", (fw, fh), color), (c * fw, r * fh))

        out = expand_3x4_to_rmxp_4x4(sheet)
        self.assertEqual(out.size, (fw * 4, fh * 4))
        for r in range(4):
            c0 = (r * 50 + 10, 20, 100, 255)
            c1 = (r * 50 + 10, 100, 100, 255)
            c2 = (r * 50 + 10, 180, 100, 255)
            expected = [c1, c0, c1, c2]
            for oc in range(4):
                self.assertEqual(out.getpixel((oc * fw + 1, r * fh + 1)), expected[oc])

    def test_animation_grid_inference(self) -> None:
        self.assertEqual(infer_animation_grid(480, 96, "horizontal_strip"), (5, 1))
        self.assertEqual(infer_animation_grid(1152, 96, "horizontal_strip"), (12, 1))
        self.assertEqual(infer_animation_grid(960, 768, "grid_5col_192"), (5, 4))
        self.assertEqual(infer_animation_grid(480, 288, "grid_5col_square"), (5, 3))
        self.assertEqual(infer_animation_grid(960, 384, "horizontal_strip"), (5, 2))


@unittest.skipUnless(ARCHIVES_DIR.exists(), "archives/ corpus not present")
class TestRealArchiveAssets(unittest.TestCase):
    """Integration tests running the real graphics & audio pipeline on archived engines & games."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="openecliptic_test_real_")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_playerworlds_142_full_tileset_slicing_sprites_items_and_audio(self) -> None:
        pw_root = ARCHIVES_DIR / "engines/playerworlds_1.4.2/playerworlds_1.4.2"
        self.assertTrue(pw_root.exists())

        profile = EngineProfile(
            family=EngineFamily.FAMILY_A,
            variant=EngineVariant.PLAYERWORLDS_142,
            root_dir=pw_root,
            client_dir=pw_root / "client",
            server_dir=pw_root / "server",
            graphics_dir=pw_root / "client/GFX",
            music_dir=pw_root / "client/music",
            sound_dir=pw_root / "client/SFX",
            tileset_columns=7,
            sprite_width=32,
            sprite_height=32,
            sprite_layout=SpriteLayout.MEGA_STRIP_12,
            transparency_mode=TransparencyMode.BLACK,
        )
        out = self.tmp / "pw_resources"
        manifest = convert_assets(profile, out, max_assets=10)

        # Tiles.bmp is 224x32000 (7 cols x 1000 rows) -> 16 slices <= 2048px tall!
        self.assertEqual(len(manifest.tilesets), 16)
        self.assertEqual(manifest.tilesets[0], "tileset_0_part0.png")
        self.assertEqual(manifest.tilesets[15], "tileset_0_part15.png")
        for ts_name in manifest.tilesets:
            with Image.open(out / "tilesets" / ts_name) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.width, 224)
                self.assertLessEqual(im.height, 2048)
                self.assertEqual(im.height % 32, 0)

        # Verify linear tile remap across slice boundaries (7 cols/row, 64 rows/part = 448 tiles/part)
        ref0 = manifest.remap_linear_tile(0, 0)
        self.assertIsNotNone(ref0)
        self.assertEqual((ref0.filename, ref0.tile_x, ref0.tile_y), ("tileset_0_part0.png", 0, 0))

        ref_last_p0 = manifest.remap_linear_tile(0, 63 * 7 + 6)
        self.assertEqual(
            (ref_last_p0.filename, ref_last_p0.tile_x, ref_last_p0.tile_y),
            ("tileset_0_part0.png", 6, 63),
        )

        ref_first_p1 = manifest.remap_linear_tile(0, 64 * 7 + 0)
        self.assertEqual(
            (ref_first_p1.filename, ref_first_p1.tile_x, ref_first_p1.tile_y),
            ("tileset_0_part1.png", 0, 0),
        )

        ref_end = manifest.remap_linear_tile(0, 999 * 7 + 6)
        self.assertEqual(
            (ref_end.filename, ref_end.tile_x, ref_end.tile_y),
            ("tileset_0_part15.png", 6, 39),
        )

        # Sprites.bmp -> 4x4 RMXP 128x128 RGBA entities
        self.assertGreater(len(manifest.sprites), 0)
        first_sp = next(iter(manifest.sprites.values()))
        with Image.open(out / "entities" / first_sp) as sp_im:
            self.assertEqual(sp_im.mode, "RGBA")
            self.assertEqual(sp_im.size, (128, 128))
            self.assertEqual(sp_im.getchannel("A").getextrema()[0], 0)

        # Items.bmp (BLACK key mode despite #181818 top-left corner on solid item #0!)
        self.assertGreaterEqual(len(manifest.items), 2)
        with Image.open(out / "items" / manifest.items[0]) as it0_im:
            self.assertEqual(it0_im.mode, "RGBA")
            self.assertEqual(it0_im.size, (32, 32))
        # Row 1 has 532/1024 #000000 background pixels -> keyed cleanly to alpha=0
        with Image.open(out / "items" / manifest.items[1]) as it1_im:
            self.assertEqual(it1_im.mode, "RGBA")
            self.assertEqual(it1_im.size, (32, 32))
            self.assertEqual(it1_im.getchannel("A").getextrema()[0], 0)

        # Audio: SFX .wav copied cleanly, MIDI preserved or synthesized cleanly
        self.assertGreater(len(manifest.sounds), 0)
        first_wav = next(iter(manifest.sounds.values()))
        self.assertTrue(first_wav.endswith(".wav"))
        self.assertTrue(is_pcm_wav(out / "sounds" / first_wav))

        tools = detect_audio_tools()
        if not (tools.fluidsynth and tools.soundfont) and not tools.timidity:
            self.assertGreater(len(manifest.unconverted_midi), 0)
            self.assertTrue((out / "music_midi_unconverted").is_dir())
            self.assertTrue(any("MIDI" in w for w in manifest.warnings))
        else:
            self.assertGreater(len(manifest.music), 0)

    def test_eclipsestable_tiles_paperdolls_bigsprites_and_mp3_to_ogg(self) -> None:
        es_root = ARCHIVES_DIR / "engines/eclipsestable/eclipsestable"
        self.assertTrue(es_root.exists())

        profile = EngineProfile(
            family=EngineFamily.FAMILY_B,
            variant=EngineVariant.ECLIPSE_STABLE,
            root_dir=es_root,
            client_dir=es_root / "Client",
            server_dir=es_root / "Server",
            graphics_dir=es_root / "Client/GFX",
            music_dir=es_root / "Client/Music",
            sound_dir=es_root / "Client/SFX",
            tileset_columns=14,  # TilesInSheets = 14 even on 256px (8-col) sheets!
            sprite_width=32,
            sprite_height=64,
            sprite_layout=SpriteLayout.MEGA_STRIP_12,
            transparency_mode=TransparencyMode.AUTO_TOP_LEFT,
            paperdoll_enabled=True,
        )
        out = self.tmp / "es_resources"
        manifest = convert_assets(profile, out, max_assets=4)

        # Tiles0..3 sliced <= 2048px tall, logical col stride = 14
        self.assertGreaterEqual(len(manifest.tilesets), 5)
        for ts_name in manifest.tilesets:
            with Image.open(out / "tilesets" / ts_name) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertLessEqual(im.height, 2048)

        # Verify TilesInSheets=14 linear remap: row 2 col 3 = 2*14 + 3 = 31 -> (3, 2)
        ref = manifest.remap_linear_tile(0, 31)
        self.assertIsNotNone(ref)
        self.assertEqual((ref.tile_x, ref.tile_y), (3, 2))
        # Out-of-width column (e.g. col 10 on a 256px/8-col sheet) safely returns None
        self.assertIsNone(manifest.remap_linear_tile(0, 10))

        # BigSprites.bmp -> 256x256 (64x64 * 4x4)
        self.assertGreater(len(manifest.big_sprites), 0)
        first_big = next(iter(manifest.big_sprites.values()))
        self.assertTrue(first_big.startswith("big_"))
        with Image.open(out / "entities" / first_big) as bim:
            self.assertEqual(bim.size, (256, 256))
            self.assertEqual(bim.mode, "RGBA")

        # Dual-mode Items.bmp -> items/ (32x32) AND paperdolls/ (plural, 128x256 4x4!)
        self.assertGreater(len(manifest.items), 0)
        self.assertGreater(len(manifest.paperdolls), 0)
        first_pd = next(iter(manifest.paperdolls.values()))
        with Image.open(out / "paperdolls" / first_pd) as pim:
            self.assertEqual(pim.size, (128, 256))
            self.assertEqual(pim.mode, "RGBA")

        # Spells.bmp -> animations/ with (12, 1) grid
        self.assertGreater(len(manifest.animations), 0)
        first_anim = next(iter(manifest.animations.values()))
        self.assertEqual(manifest.animation_grids[first_anim], (12, 1))

        # MP3 music in Eclipse Stable -> transcoded via ffmpeg to real Ogg Vorbis!
        if shutil.which("ffmpeg"):
            self.assertGreater(len(manifest.music), 0)
            ogg_file = next(iter(manifest.music.values()))
            self.assertTrue(ogg_file.endswith(".ogg"))
            self.assertTrue(is_ogg_vorbis(out / "music" / ogg_file))

    def test_eclipseorigins_23_bmp_colorkey_torture_test(self) -> None:
        eo23_root = ARCHIVES_DIR / "engines/eclipseorigins_2.3/eclipseorigins_2.3"
        self.assertTrue(eo23_root.exists())

        profile = EngineProfile(
            family=EngineFamily.FAMILY_C,
            variant=EngineVariant.ECLIPSE_ORIGINS_23,
            root_dir=eo23_root,
            client_dir=eo23_root / "client",
            server_dir=eo23_root / "server",
            sprite_layout=SpriteLayout.PER_FILE_RMXP_4X4,
            transparency_mode=TransparencyMode.AUTO_TOP_LEFT,
        )
        out = self.tmp / "eo23_resources"
        manifest = convert_assets(profile, out, max_assets=5)

        # Tilesets sliced <= 2048px (EO 2.3 has 256x8224 BMP tilesets!)
        self.assertGreater(len(manifest.tilesets), 0)
        for ts_name in manifest.tilesets:
            with Image.open(out / "tilesets" / ts_name) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertLessEqual(im.height, 2048)

        # Sprites (limegreen #32CD32 / magenta #FF00FF top-left keyed to alpha=0!)
        self.assertGreater(len(manifest.sprites), 0)
        for fname in manifest.sprites.values():
            with Image.open(out / "entities" / fname) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.getpixel((0, 0))[3], 0)

        # Paperdolls (#FF00FF keyed to alpha=0 in paperdolls/ plural!)
        self.assertGreater(len(manifest.paperdolls), 0)
        for fname in manifest.paperdolls.values():
            with Image.open(out / "paperdolls" / fname) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.getpixel((0, 0))[3], 0)

        # Items (64x32 BMP -> cropped to 32x32 RGBA transparent icon!)
        self.assertGreater(len(manifest.items), 0)
        for fname in manifest.items.values():
            with Image.open(out / "items" / fname) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.size, (32, 32))
                self.assertEqual(im.getpixel((0, 0))[3], 0)

        # Animations (horizontal strip grids recorded)
        self.assertGreater(len(manifest.animations), 0)
        for fname in manifest.animations.values():
            h_f, v_f = manifest.animation_grids[fname]
            self.assertGreaterEqual(h_f, 1)
            self.assertEqual(v_f, 1)

    def test_eclipseorigins_30_dx8_png_and_audio(self) -> None:
        eo30_root = ARCHIVES_DIR / "engines/eclipseorigins_3.0/eclipseorigins_3.0"
        self.assertTrue(eo30_root.exists())

        profile = EngineProfile(
            family=EngineFamily.FAMILY_C,
            variant=EngineVariant.ECLIPSE_ORIGINS_30,
            root_dir=eo30_root,
            client_dir=eo30_root / "client",
            server_dir=eo30_root / "server",
            sprite_layout=SpriteLayout.PER_FILE_RMXP_4X4,
            transparency_mode=TransparencyMode.ALPHA,
        )
        out = self.tmp / "eo30_resources"
        manifest = convert_assets(profile, out, max_assets=5)

        self.assertEqual(len(manifest.tilesets), 5)
        self.assertEqual(len(manifest.sprites), 5)
        self.assertEqual(len(manifest.paperdolls), 5)
        self.assertEqual(len(manifest.items), 5)
        self.assertEqual(len(manifest.fogs), 5)
        self.assertGreater(len(manifest.sounds), 0)

        # EO 3.0 64x32 PNG items crop cleanly to 32x32 transparent PNG
        for fname in manifest.items.values():
            with Image.open(out / "items" / fname) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.size, (32, 32))
                self.assertEqual(im.getchannel("A").getextrema()[0], 0)

    def test_crystalshire_de_5col_animations_and_magenta_bmp_rule(self) -> None:
        cs_root = ARCHIVES_DIR / "games/crystalshire_de/crystalshire_de"
        self.assertTrue(cs_root.exists())

        profile = EngineProfile(
            family=EngineFamily.FAMILY_C,
            variant=EngineVariant.CRYSTALSHIRE_DE,
            root_dir=cs_root,
            client_dir=cs_root / "client",
            server_dir=cs_root / "server",
            sprite_layout=SpriteLayout.PER_FILE_RMXP_4X4,
            transparency_mode=TransparencyMode.AUTO_TOP_LEFT,
            animation_layout="grid_5col_192",
        )
        out = self.tmp / "csde_resources"
        manifest = convert_assets(profile, out)

        # Animation 1.png is 960x768 -> (5, 4) RMXP 192x192 grid!
        self.assertIn(1, manifest.animations)
        self.assertEqual(manifest.animation_grids[manifest.animations[1]], (5, 4))
        self.assertIn(1, manifest.paperdolls)
        self.assertIn(1, manifest.sprites)

        # Also verify Crystalshire DE hardcoded #FF00FF BMP handling on a synthetic CSDE client dir
        syn_root = self.tmp / "csde_bmp_synth"
        (syn_root / "client/data files/graphics/characters").mkdir(parents=True)
        bmp_im = Image.new("RGB", (128, 128), (255, 0, 255))
        bmp_im.putpixel((0, 0), (10, 10, 10))  # Non-magenta corner proves MAGENTA override fires!
        bmp_im.putpixel((64, 64), (0, 200, 100))
        bmp_im.save(syn_root / "client/data files/graphics/characters/1.bmp", format="BMP")

        syn_profile = EngineProfile(
            family=EngineFamily.FAMILY_C,
            variant=EngineVariant.CRYSTALSHIRE_DE,
            root_dir=syn_root,
            client_dir=syn_root / "client",
            sprite_layout=SpriteLayout.PER_FILE_RMXP_4X4,
            transparency_mode=TransparencyMode.AUTO_TOP_LEFT,
        )
        syn_out = self.tmp / "csde_bmp_out"
        syn_manifest = convert_assets(syn_profile, syn_out, skip_audio=True)
        with Image.open(syn_out / "entities" / syn_manifest.sprites[1]) as out_im:
            self.assertEqual(out_im.getpixel((0, 0)), (10, 10, 10, 255))
            self.assertEqual(out_im.getpixel((1, 0))[3], 0)
            self.assertEqual(out_im.getpixel((64, 64)), (0, 200, 100, 255))

    def test_skywyre_3_three_frame_sprites_expand_to_4x4(self) -> None:
        sky_root = ARCHIVES_DIR / "games/skywyre_3"
        self.assertTrue(sky_root.exists())

        profile = EngineProfile(
            family=EngineFamily.FAMILY_C,
            variant=EngineVariant.SKYWYRE_3,
            root_dir=sky_root,
            client_dir=sky_root / "client",
            server_dir=sky_root / "server",
            sprite_layout=SpriteLayout.PER_FILE_RMVX_3X4,
            transparency_mode=TransparencyMode.ALPHA,
        )
        out = self.tmp / "skywyre_resources"
        manifest = convert_assets(profile, out, max_assets=5, skip_audio=True)

        self.assertGreater(len(manifest.sprites), 0)
        # Verify 96x128 3-column Skywyre sprite expanded to 128x128 4x4 RMXP!
        expanded_128 = False
        for fname in manifest.sprites.values():
            with Image.open(out / "entities" / fname) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.width % 4, 0)
                self.assertEqual(im.height % 4, 0)
                if im.size == (128, 128):
                    expanded_128 = True
        self.assertTrue(expanded_128, "Expected at least one 96x128 Skywyre sprite expanded to 128x128")

    def test_eo434_mixed_case_png_and_default_subdir_discovery(self) -> None:
        eo434_root = ARCHIVES_DIR / "community/eclipseorigins_4.3.4_release"
        self.assertTrue(eo434_root.exists())

        profile = EngineProfile(
            family=EngineFamily.FAMILY_C,
            variant=EngineVariant.ECLIPSE_ORIGINS_434,
            root_dir=eo434_root,
            client_dir=eo434_root / "client",
            server_dir=eo434_root / "server",
            sprite_layout=SpriteLayout.PER_FILE_RMXP_4X4,
            transparency_mode=TransparencyMode.ALPHA,
        )
        out = self.tmp / "eo434_resources"
        # Convert enough sprites to include 12.PNG (uppercase extension!)
        manifest = convert_assets(profile, out, max_assets=15, skip_audio=True)

        self.assertIn(12, manifest.sprites)
        self.assertEqual(manifest.sprites[12], "12.png")
        self.assertTrue((out / "entities/12.png").exists())
        with Image.open(out / "entities/12.png") as im:
            self.assertEqual(im.mode, "RGBA")
            self.assertEqual(im.size, (132, 144))

        # Tileset 2.PNG (uppercase!) also discovered and lowercased
        self.assertIn(2, manifest.tileset_parts)
        for fname in manifest.tilesets:
            self.assertEqual(fname, fname.lower())

        # Indexed+tRNS resources converted cleanly to RGBA
        self.assertGreater(len(manifest.resources), 0)
        first_res = next(iter(manifest.resources.values()))
        with Image.open(out / "resources" / first_res) as rim:
            self.assertEqual(rim.mode, "RGBA")

    def test_eclipseworlds_127_ogg_sfx_to_wav_and_square_animations(self) -> None:
        ew_root = ARCHIVES_DIR / "engines/eclipseworlds_1.2.7/eclipseworlds_1.2.7"
        self.assertTrue(ew_root.exists())

        profile = EngineProfile(
            family=EngineFamily.FAMILY_C,
            variant=EngineVariant.ECLIPSE_WORLDS_127,
            root_dir=ew_root,
            client_dir=ew_root / "Client",
            server_dir=ew_root / "Server",
            sprite_layout=SpriteLayout.PER_FILE_RMXP_4X4,
            transparency_mode=TransparencyMode.ALPHA,
            animation_layout="grid_5col_square",
        )
        out = self.tmp / "ew_resources"
        manifest = convert_assets(profile, out, max_assets=5)

        # Eclipse Worlds stores 208 .ogg sound effects -> transcoded via ffmpeg to PCM .wav!
        if shutil.which("ffmpeg"):
            self.assertGreater(len(manifest.sounds), 0)
            wav_name = next(iter(manifest.sounds.values()))
            self.assertTrue(wav_name.endswith(".wav"))
            self.assertTrue(is_pcm_wav(out / "sounds" / wav_name))

        # 5-col square animation grids recorded cleanly
        self.assertGreater(len(manifest.animations), 0)
        for fname in manifest.animations.values():
            h_f, v_f = manifest.animation_grids[fname]
            self.assertEqual(h_f, 5)
            self.assertGreaterEqual(v_f, 1)

    def test_ogg_music_passthrough_and_color_key_override(self) -> None:
        ref_ogg = ARCHIVES_DIR / "intersect-reference-assets/resources/music/Winding-Down_Looping.ogg"
        self.assertTrue(ref_ogg.exists())
        syn_root = self.tmp / "ogg_synth"
        (syn_root / "client/music").mkdir(parents=True)
        (syn_root / "client/GFX").mkdir(parents=True)
        shutil.copy2(ref_ogg, syn_root / "client/music/Theme.ogg")
        # Create a BMP with #112233 background tested via CLI convenience `color_key="#112233"`
        im = Image.new("RGB", (32, 32), (0x11, 0x22, 0x33))
        im.putpixel((10, 10), (255, 255, 255))
        im.save(syn_root / "client/GFX/Items.bmp", format="BMP")

        profile = EngineProfile(
            family=EngineFamily.FAMILY_A,
            variant=EngineVariant.PLAYERWORLDS_142,
            root_dir=syn_root,
            client_dir=syn_root / "client",
            graphics_dir=syn_root / "client/GFX",
            music_dir=syn_root / "client/music",
        )
        out = self.tmp / "ogg_out"
        manifest = convert_assets(profile, out, color_key="#112233")

        self.assertEqual(manifest.resolve_music("Theme.ogg"), "theme.ogg")
        self.assertTrue(is_ogg_vorbis(out / "music/theme.ogg"))
        with Image.open(out / "items" / manifest.items[0]) as item_im:
            self.assertEqual(item_im.getpixel((0, 0))[3], 0)
            self.assertEqual(item_im.getpixel((10, 10)), (255, 255, 255, 255))


if __name__ == "__main__":
    unittest.main()
