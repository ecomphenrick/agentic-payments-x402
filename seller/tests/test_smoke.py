from seller import main


def test_main_roda(capsys):
    main()
    assert "seller" in capsys.readouterr().out
