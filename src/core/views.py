from django.shortcuts import render, redirect, get_object_or_404
from .forms import AccommodationUnitForm
from .models import AccommodationUnit

def home(request):
    return render(request, 'core/home.html')

def add_accommodation_unit(request):
    if request.method == 'POST':
        form = AccommodationUnitForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            return redirect('accommodation_list')
    else:
        form = AccommodationUnitForm()
    return render(request, 'core/add_accommodation_unit.html', {'form': form})

def accommodation_list(request):
    units = AccommodationUnit.objects.all()
    return render(request, 'core/accommodation_list.html', {'units': units})

def edit_accommodation_unit(request, pk):
    unit = get_object_or_404(AccommodationUnit, pk=pk)
    if request.method == 'POST':
        form = AccommodationUnitForm(request.POST, request.FILES, instance=unit)
        if form.is_valid():
            form.save()
            return redirect('accommodation_list')
    else:
        form = AccommodationUnitForm(instance=unit)
    return render(request, 'core/edit_accommodation_unit.html', {'form': form, 'unit': unit})

def delete_accommodation_unit(request, pk):
    unit = get_object_or_404(AccommodationUnit, pk=pk)
    if request.method == 'POST':
        unit.delete()
        return redirect('accommodation_list')
    return render(request, 'core/delete_accommodation_unit.html', {'unit': unit})