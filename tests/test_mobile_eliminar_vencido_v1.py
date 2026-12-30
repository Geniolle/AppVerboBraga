from datetime import date

from appgenesis.services.mobile_forms import record_vencido

TODAY = date(2027, 2, 8)


def test_registo_com_data_passada_esta_vencido():
    assert record_vencido({"values": {"data_fim": "2027-02-07"}}, TODAY) is True


def test_registo_de_hoje_ainda_nao_esta_vencido():
    assert record_vencido({"values": {"data_fim": "2027-02-08"}}, TODAY) is False


def test_registo_futuro_nao_esta_vencido():
    assert record_vencido({"values": {"data_inicio": "2027-02-01", "data_fim": "2027-02-15"}}, TODAY) is False


def test_vencido_usa_a_data_mais_recente_dos_campos():
    values = {"data_inicio": "2027-01-01", "data_fim": "2027-02-20", "motivo": "2020-01-01"}
    assert record_vencido({"values": values}, TODAY) is False


def test_sem_datas_nao_esta_vencido():
    assert record_vencido({"values": {"motivo": "Viagem"}}, TODAY) is False
