import matplotlib
import matplotlib.pyplot as plt
from dataclasses import dataclass


def ppt_mode():
    matplotlib.rcParams['text.usetex'] = False
    plt.rcParams['font.size'] = 12 # 기본 글씨 크기 설정
    plt.rcParams['font.family'] = 'sans-serif' # 기본 글꼴 설정
    plt.rcParams['axes.titlesize'] = 12 # 제목의 기본 글씨 크기 설정
    plt.rcParams['axes.labelsize'] = 12 # 축 라벨의 기본 글씨 크기 설정
    plt.rcParams['xtick.labelsize'] = 12 # x축 눈금 라벨의 기본 글씨 크기 설정
    plt.rcParams['ytick.labelsize'] = 12 # y축 눈금 라벨의 기본 글씨 크기 설정
    plt.rcParams['legend.fontsize'] = 12 # 범례의 기본 글씨 크기 설정
    plt.rcParams['lines.linewidth'] = 0.5 # 축 선의 두께 설정

def paper_mode():
    matplotlib.rcParams['text.usetex'] = True
    plt.rcParams['font.size'] = 7 # 기본 글씨 크기 설정
    plt.rcParams['font.family'] = 'serif' # 기본 글꼴 설정
    plt.rcParams['axes.titlesize'] = 7 # 제목의 기본 글씨 크기 설정
    plt.rcParams['axes.labelsize'] = 8 # 축 라벨의 기본 글씨 크기 설정
    plt.rcParams['xtick.labelsize'] = 7 # x축 눈금 라벨의 기본 글씨 크기 설정
    plt.rcParams['ytick.labelsize'] = 7 # y축 눈금 라벨의 기본 글씨 크기 설정
    plt.rcParams['legend.fontsize'] = 7 # 범례의 기본 글씨 크기 설정
    plt.rcParams['lines.linewidth'] = 1.5 # 축 선의 두께 설정

@dataclass(frozen=True)
class PlotConfig:
    minimal_size: float = 85/72
    single_column: float = 255/72
    one_and_half_column: float = 397/72
    double_column: float = 539/72