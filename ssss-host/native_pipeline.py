import sys
import integrate as I
import smoke
if __name__ == '__main__':
    if sys.argv[1:] == ['probe']:
        I.prepare_native()
        smoke.main()
    elif sys.argv[1:] == ['link']:
        I.ios()
    else:
        raise SystemExit('Specify probe or link')
