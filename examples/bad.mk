# Deliberately bad makefile: run
#   python3 -m qnxcompat validate-mk examples/bad.mk
# to see MK_NO_QNX_HOST, MK_GCC_NOT_QCC, MK_HARDCODED_PATH and more.

CC=gcc
CFLAGS=-O2 -I/home/user/qnx800/target/qnx/usr/include
LDFLAGS=-L/home/user/qnx800/target/qnx/aarch64le/usr/lib

all: demo

demo: main.c
	$(CC) $(CFLAGS) -o demo main.c $(LDFLAGS) -lm

clean:
	rm -f demo
