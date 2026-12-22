import unittest
from unittest.mock import Mock, patch

from nivon.carga import aplicar_visoes as visoes


class TestVisoes(unittest.TestCase):
    def test_aplica_e_confere(self):
        cliente = Mock()
        cliente.get_table.return_value.table_type = "VIEW"
        visoes.aplicar_visoes(cliente, "nivon-data")
        sql, = cliente.query.call_args.args
        self.assertIn("CREATE OR REPLACE VIEW `nivon-data.nivon_core.frete_imea`", sql)
        self.assertNotIn("${PROJECT_ID}", sql)
        cliente.query.return_value.result.assert_called_once_with()
        cliente.get_table.assert_called_once_with("nivon-data.nivon_core.frete_imea")

    def test_recusa_antes_da_consulta(self):
        valido = "CREATE OR REPLACE VIEW `${PROJECT_ID}.nivon_core.frete_imea` AS SELECT 1;"
        for sql in (valido.replace("frete_imea", "outra"), valido * 2, "DROP TABLE x",
                    valido.replace("VIEW", "TABLE"), valido + " DELETE FROM x", ""):
            with self.subTest(sql=sql), patch("pathlib.Path.read_text", return_value=sql):
                cliente = Mock()
                with self.assertRaises(ValueError):
                    visoes.aplicar_visoes(cliente, "nivon-data")
                cliente.query.assert_not_called()

    def test_falhas_propagadas(self):
        cliente = Mock()
        with self.assertRaises(ValueError):
            visoes.aplicar_visoes(cliente, "x`; DROP TABLE x")
        cliente.get_table.return_value.table_type = "TABLE"
        with self.assertRaises(RuntimeError):
            visoes.aplicar_visoes(cliente, "nivon-data")
        cliente.query.return_value.result.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            visoes.aplicar_visoes(cliente, "nivon-data")
