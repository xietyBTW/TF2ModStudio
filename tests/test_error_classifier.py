import unittest

from src.shared.error_classifier import classify


class ErrorClassifierTests(unittest.TestCase):
    def test_tf2_path_not_specified_ru(self):
        title, desc = classify("Не указана папка TF2", language="ru")
        self.assertIn("TF2", title)
        self.assertIn("настройк", desc.lower())

    def test_tf2_path_not_specified_en(self):
        title, desc = classify("TF2 folder not specified", language="en")
        self.assertIn("TF2", title)
        self.assertIn("settings", desc.lower())

    def test_too_many_materials_is_not_a_generic_compile_error(self):
        title, _ = classify('studiomdl.exe ERROR: Too many materials used, max 32', 'ru')
        self.assertEqual(title, 'Слишком много материалов')

    def test_bad_qc_line_is_blamed_on_the_qc_not_on_the_decompiler(self):
        failed = 'Compilation failed: studiomdl.exe ERROR: c:\\t\\c_x.qc(3): - '
        self.assertEqual(classify(failed + 'bad command $modelnameX', 'ru')[0],
                         'Ошибка в QC модели')
        self.assertEqual(classify(failed + 'Too many materials used, max 32', 'ru')[0],
                         'Слишком много материалов')

    def test_deleted_sheen_pattern_says_where_to_fix_it(self):
        title, desc = classify("sheen pattern u0e570d87 not found in work/sheen_patterns", "ru")
        self.assertEqual(title, "Узор блеска удалён")
        self.assertIn("Блеск киллстрика", desc)

    def test_crowbar_missing(self):
        title, _ = classify("Crowbar CLI missing: tools/crowbar/x.exe", language="en")
        self.assertIn("Crowbar", title)

    def test_unknown_message_falls_back_ru(self):
        title, desc = classify("какая-то совершенно неизвестная ошибка xyz", language="ru")
        self.assertIn("непредвиденная", title.lower())
        self.assertTrue(desc)

    def test_unknown_message_falls_back_en(self):
        title, desc = classify("totally unknown error xyz", language="en")
        self.assertIn("unexpected", title.lower())
        self.assertTrue(desc)

    def test_model_work_error(self):
        title_ru, _ = classify("Ошибка при работе с моделью: details", language="ru")
        title_en, _ = classify("Error while working with model: details", language="en")
        self.assertIn("модели", title_ru.lower())
        self.assertIn("model", title_en.lower())

    def test_case_insensitive(self):
        a = classify("TF2 FOLDER NOT SPECIFIED", language="en")
        b = classify("tf2 folder not specified", language="en")
        self.assertEqual(a, b)

    def test_classify_returns_pair_of_strings(self):
        for msg in ["", "x", "Не указана папка TF2"]:
            result = classify(msg, language="ru")
            self.assertEqual(len(result), 2)
            self.assertTrue(all(isinstance(s, str) and s for s in result))


if __name__ == "__main__":
    unittest.main()


def test_missing_game_model_is_explained():
    """Раньше это была «непредвиденная ошибка» без совета"""
    from src.shared.error_classifier import classify
    title, text = classify("Модель не найдена в VPK", "ru")
    assert "не найдена в игре" in title and "целостность" in text
    title, text = classify("Model not found in VPK", "en")
    assert "wasn't found" in title and "integrity" in text


VPK_OOM = ("Ошибка при создании VPK: Ошибка создания VPK файла\nSTDOUT: Out of memory or "
           "address space.  Texture quality setting may be too high.\n\x1b[0m\nSTDERR: ")


def test_vpk_out_of_memory_says_what_to_do():
    from src.shared.error_classifier import classify
    title, text = classify(VPK_OOM, "ru")
    assert "уменьшите размер" in title and "гиф" in text


def test_failed_build_shows_title_not_tool_output():
    from src.app.build_editor import _failure_text
    assert _failure_text(VPK_OOM, "en") == "The mod is too large: lower the texture size"
    # Без правила текст остаётся: «непредвиденная ошибка» сказала бы меньше
    assert _failure_text("что-то странное", "ru") == "что-то странное"
