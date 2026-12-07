from buyer import main


def test_main_roda(capsys):
    main()
    assert "buyer" in capsys.readouterr().out
